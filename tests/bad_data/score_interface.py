"""Round 3, part 5: the interface analyst's 15 cases (three_people/interface-analyst.md), each sent once.

Made-up data only. The real frame reader and the real handler, with a stand-in database that has the real
one's rule for a number that comes twice. This prints what the listener did. The verdicts are in docs/lab/bad-data.md.
Run: python tests/bad_data/score_interface.py
"""
from __future__ import annotations

import collections
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from monitor import clients as clients_mod, clock, hl7lite, listener, mllp  # noqa: E402

O = (ROOT / "data" / "samples" / "omi_o23_v2.8.hl7").read_text(encoding="utf-8").replace("\n", "\r")
O = O if O.endswith("\r") else O + "\r"
NY, CHICAGO = ZoneInfo("America/New_York"), ZoneInfo("America/Chicago")
T = datetime(2025, 3, 4, 14, 16, tzinfo=timezone.utc)
CLIENT = clients_mod.Client("003", "client-003", "America/New_York")
STAT = "TQ1|1||||||20250304100000||S"


def local(t: datetime, zone=NY, offset=False) -> str:
    return t.astimezone(zone).strftime("%Y%m%d%H%M%S" + ("%z" if offset else ""))


def seg(m: str, name: str, fn) -> str:
    return "\r".join(fn(l) if l.startswith(name) else l for l in m.split("\r"))


def fld(line: str, n: int, v: str) -> str:
    p = line.split("|")
    i = n - 1 if line.startswith("MSH") else n
    p += [""] * (i + 1 - len(p))
    p[i] = v
    return "|".join(p)


def order(n: str, event: datetime, sent: datetime, *, tq1: str = "", control: str = "") -> str:
    """The sample order with the case's numbers. n is seven digits, such as 0001001."""
    m = O.replace("ORD0000001", control or f"ORD{n}").replace("PLC0000001", f"PLC{n}").replace("FIL0000001", f"FIL{n}")
    m = m.replace("MRN1000001", f"MRN1{n[1:]}").replace("ACC00000001", f"ACC0{n}")
    m = seg(seg(m, "ORC", lambda l: fld(l, 9, local(event))), "MSH", lambda l: fld(l, 7, local(sent)))
    return seg(m, "TQ1", lambda l: tq1) if tq1 else m


def result(n: str, control: str, sent: datetime, changed: datetime, *, status: str = "F", pid: str = "", text: str = "No acute finding.") -> str:
    msh = fld(fld(fld(O.split("\r")[0], 7, local(sent)), 9, "ORU^R01^ORU_R01"), 10, control)
    pid = pid or O.split("\r")[1].replace("MRN1000001", f"MRN1{n[1:]}")
    obr = "|".join(["OBR", "1", f"PLC{n}^RIS", f"FIL{n}^RIS", "73562^Radiologic examination knee 3 views LT^C4"] + [""] * 17 + [local(changed), "", "", status])
    return "\r".join([msh, pid, obr, f"OBX|1|TX|RPT^Report text^L||{text}||||||{status}"]) + "\r"


class Store:
    def __init__(self):
        self.rows, self.down, self.duplicates = {}, False, 0

    def save(self, row):
        if self.down:
            raise OSError("the database is down")
        if "\x00" in row["raw"]:
            raise ValueError("a zero byte")
        old = self.rows.get(row["control_id"])
        if old is not None:
            if listener.same_message(old["raw"], row["raw"]):
                self.duplicates += 1
                return False
            row = listener.second_with_same_number(row)
            self.rows[row["control_id"]] = row
            return "other"
        self.rows[row["control_id"]] = row
        return True


class Told(listener.NoAlerts):
    def __init__(self):
        self.reasons, self.counts, self.mails = [], [], []

    def raise_(self, **k):
        self.reasons.append(k.get("reason"))
        self.mails.append(k)

    def ours(self, key, *a, **k):
        self.reasons.append(key)

    def count(self, what, kind=""):
        self.counts.append(kind)


class Rig:
    def __init__(self, at: datetime = T):
        self.sim = clock.SimClock(at)
        clock.use(self.sim)
        self.store, self.told, self.logs, self.reader, self.codes = Store(), Told(), [], mllp.Reader(), []
        self.handle = listener.make_handler(self.store, log=self.logs.append, alerts=self.told)

    def at(self, t: datetime):
        self.sim.advance((t - self.sim.now()).total_seconds())
        return self

    def send(self, m, enc="utf-8"):
        data = m if isinstance(m, bytes) else mllp.SB + m.encode(enc) + mllp.EB + mllp.CR
        for item in self.reader.take(data):
            reply = self.handle.problem(item, "test", CLIENT) if isinstance(item, mllp.Problem) else self.handle(item, "test", CLIENT)
            if reply:
                self.codes.append(hl7lite.Message(reply).field("MSA", 1))
        return self


def minutes(n: float) -> timedelta:
    return timedelta(minutes=n)


def i1(r):
    r.send(result("0001001", "RES0001001", T, T - minutes(1)))
    r.at(T + minutes(2)).send(order("0001001", T - minutes(40), T - minutes(39)))


def i2(r):
    r.send(order("0002001", T - minutes(1), T))
    r.at(T + minutes(60)).send(result("0002001", "RES0002001", T + minutes(60), T + minutes(59)))
    r.at(T + minutes(90)).send(result("0002001", "RES0002002", T + minutes(90), T + minutes(89), status="C", text="Corrected. Small joint effusion."))


def i3(r):
    a = order("0003001", T - minutes(1), T)
    r.send(a)
    r.at(T + minutes(60)).send(result("0003001", "RES0003001", T + minutes(60), T + minutes(59)))
    r.at(T + timedelta(hours=24)).send(a)


def i4(r):
    r.send(order("0004001", T - minutes(1), T))
    b = order("0004002", T + minutes(9), T + minutes(10), tq1=STAT, control="ORD0004001").replace("ASHFORD^AVERY", "BRANTLEY^ROWAN")
    r.at(T + minutes(10)).send(b)


def i5(r):
    r.at(datetime(2025, 11, 2, 6, 35, tzinfo=timezone.utc))
    m = order("0005001", T, T, tq1="TQ1|1||||||20251102020000||S")
    r.send(seg(seg(m, "ORC", lambda l: fld(l, 9, "20251102013000")), "MSH", lambda l: fld(l, 7, "20251102013100")))


def i6(r):
    m = order("0006001", T - minutes(1), T, tq1=STAT).replace("ASHFORD^AVERY", "MUÑOZ^JOSÉ")
    r.send(m, enc="latin-1")


def i7(r):
    frames = b""
    for n in range(1, 501):
        event = T - timedelta(hours=9) + minutes(n)
        frames += mllp.frame(order(f"007{n:04d}", event, event + minutes(1), tq1=STAT if n % 50 == 0 else ""))
    r.send(frames)


def i8(r):
    m = order("0008001", T - minutes(1), T, tq1=STAT).replace("ASHFORD^AVERY", "ZZTEST^PATIENT")
    r.send(seg(m, "MSH", lambda l: fld(l, 11, "T")))
    r.at(T + timedelta(hours=24))


def i9(r):
    a = order("0009001", T - minutes(1), T)
    r.send(a)
    b = order("0009001", T + minutes(29), T + minutes(30), tq1=STAT, control="ORD0009002")
    r.at(T + minutes(30)).send(seg(b, "ORC", lambda l: fld(l, 1, "XO")))


def i10(r):
    r.send(order("0010001", T - minutes(1), T, tq1=STAT))
    b = order("0010001", T + minutes(19), T + minutes(20), tq1=STAT, control="ORD0010002")
    r.at(T + minutes(20)).send(seg(b, "ORC", lambda l: fld(fld(l, 1, "CA"), 5, "CA")))
    r.at(T + timedelta(hours=24))


def i11(r):
    r.send(order("0011001", T - minutes(1), T))
    msh = fld(fld(fld(O.split("\r")[0], 7, local(T + minutes(10))), 9, "ADT^A40^ADT_A39"), 10, "ADT0011001")
    pid = "PID|1||MRN1011099^^^HARBORLINE^MR||ASHFORD^AVERY||19420305|F"
    r.at(T + minutes(10)).send("\r".join([msh, f"EVN|A40|{local(T + minutes(10))}", pid, "MRG|MRN1011001^^^HARBORLINE^MR"]) + "\r")
    r.at(T + minutes(40)).send(result("0011001", "RES0011001", T + minutes(40), T + minutes(39), pid=pid))


def i12(r):
    lines = O.split("\r")
    msh = fld(fld(fld(fld(fld(lines[0], 4, "LAKEVIEW"), 7, local(T, CHICAGO, True)), 9, "ORM^O01"), 10, "ORD0012001"), 12, "2.4")
    orc = f"ORC|NW|PLC0012001^RIS|FIL0012001^RIS||SC||^^^^^S||{local(T - minutes(1), CHICAGO, True)}"
    obr = next(l for l in lines if l.startswith("OBR")).replace("PLC0000001", "PLC0012001").replace("FIL0000001", "FIL0012001")
    r.send("\r".join([msh, lines[1].replace("MRN1000001", "MRN1012001"), lines[2], orc, obr]) + "\r")


def i13(r):
    a = order("0013001", T - minutes(1), T, tq1=STAT)
    r.store.down = True
    r.send(a)
    r.store.down = False
    r.at(T + minutes(3)).send(a)


def i14(r):
    body = f"FHS|^~\\&|RIS|HARBORLINE|PACS|HARBORLINE|{local(T)}\rBHS|^~\\&|RIS|HARBORLINE|PACS|HARBORLINE|{local(T)}\r"
    for k in (1, 2, 3):
        body += order(f"001400{k}", T - minutes(1), T, tq1=STAT if k == 2 else "")
    r.send(body + "BTS|3\rFTS|1\r")


def i15(r):
    r.send(order("0015001", T - minutes(1), T, tq1="TQ1|1||||||20250304100000||UR^Urgent today^L"))


CASES = [i1, i2, i3, i4, i5, i6, i7, i8, i9, i10, i11, i12, i13, i14, i15]
SECRET = ["ASHFORD", "AVERY", "BRANTLEY", "ROWAN", "MUÑOZ", "ZZTEST", "MRN1", "PLC00", "FIL00", "ORD00", "RES00", "ACC0", "19420305"]


def main() -> None:
    for fn in CASES:
        name = fn.__name__.upper()
        r = Rig()
        try:
            fn(r)
        except Exception as e:  # noqa: BLE001
            print(f"{name} | CRASH: {type(e).__name__}: {str(e)[:160]}")
            clock.use(None)
            continue
        rows = list(r.store.rows.values())
        mail = " ".join(str(v) for m in r.told.mails for v in m.values())
        codes = dict(collections.Counter(r.codes)) if len(r.codes) > 6 else r.codes
        kinds = dict(collections.Counter(f"{x['kind']} {x['priority'] or ''}".strip() for x in rows))
        print(f"{name} | replies: {codes} | kept: {len(rows)} {kinds} | same again: {r.store.duplicates} | told: {dict(collections.Counter(r.told.reasons))}"
              f" | in a mail that must not be: {[s for s in SECRET if s in mail]}")
        for x in rows[:3]:
            flags = {k: v for k, v in x["flags"].items() if v}
            when = x["event_time_utc"].strftime("%m-%d %H:%M") if x["event_time_utc"] else None
            print(f"      {x['kind']} v{x['hl7_version']} {x['priority']} from {x['priority_field']} | event (UTC): {when} | flags: {flags} | notes: {x['notes']}"[:420])
        if name == "I7":
            off = sum(1 for x in rows if x["event_time_utc"] == x["received_lab_utc"])
            print(f"      of 500: {off} have our time of receipt as their event time")
        clock.use(None)


if __name__ == "__main__":
    main()

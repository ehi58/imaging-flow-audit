"""Look at a client's settings files before any of them is loaded into our copy of the engine.

    python -m lab.settings_check.check.files <folder with the client's channel exports>

It ends with one answer, like the file check of the billing review:

    done              every channel can be loaded, and every address points at a stand-in
    done, with notes  a channel was stopped, with the reason (an address with no stand-in, or a kind of
                      connection the check has no stand-in for)
    a question first  the export is from a newer engine than ours, or a channel needs a library we don't have
    files not usable  not an export, cut off, empty, or passwords are still in the settings

Rules:
- A password is never read out, copied or loaded. The answer names the places, never the values.
- Every address in the settings is listed. Each one is pointed at a stand-in from the table. A channel
  with an address that has no stand-in is switched off before the load. It never gets to try.
- An address stays on the PC. A mail holds counts and channel names only (rule P2).
- Fixed rules only. The same file gives the same answer every time.

What a program can't see: an address that a script builds from parts at run time. That is why the copy's
network is shut as well (compose.yaml). The two together are the safety: this check, and no way out.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

DONE, NOTES, QUESTION, NOT_USABLE = "done", "done, with notes", "a question first", "files not usable"
FILE, OURS = "the file", "our side"
OUR_NEWEST = "4.7.0"        # the newest engine the lab runs (lab/IMAGES.md)
LISTENERS = {"TCP Listener", "HTTP Listener", "DICOM Listener", "Web Service Listener"}
SOURCES_THAT_WAIT = LISTENERS | {"Channel Reader"}      # they wait for a message; they fetch nothing
DEFAULT_RESOURCE = "Default Resource"                   # the one library set every engine has (seen in the lab's own exports)
SECRET_TAG = re.compile(r"(?i)pass(word|phrase)|secret|credential|api_?key|token")
REFERENCE = re.compile(r"^\$\{[^}]+\}$")                # a name that points at a value kept elsewhere, not the value
URL = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]{1,15}://[^\s\"'<>\\)]+")
URL_SECRET = re.compile(r"://[^/\s:@\"']+:[^/\s@\"']+@")
IP4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
OPENS = re.compile(r"java\.net\.|\bnew\s+Socket\b|HttpClient|URLConnection|\bjdbc:|SmtpConnection|DatabaseConnectionFactory|FileUtil\.")
SCRIPT_SECRET = re.compile(r"(?i)\b(pass(word|phrase)?|secret|api_?key|token)\b\s*[:=]\s*['\"][^'\"]{3,}['\"]")
SCRIPTS = ("preprocessingScript", "postprocessingScript", "deployScript", "undeployScript")


@dataclass
class Issue:
    level: str            # "note", "question" or "not usable"
    reason: str
    side: str
    file: str
    text: str             # for the mail and the one-page answer: no address, no value
    ask: str = ""         # what to ask the client, or what to do
    local: list[str] = field(default_factory=list)    # for the PC only: may hold addresses


@dataclass
class Result:
    issues: list[Issue] = field(default_factory=list)
    channels: dict[str, tuple[str, str]] = field(default_factory=dict)   # id -> (name, the XML to load); empty unless the files can be used
    addresses: list[dict] = field(default_factory=list)                  # every address found: channel, where, address, stand-in. For the PC only.
    stopped: dict[str, str] = field(default_factory=dict)                # channel name -> why it was switched off
    files: int = 0

    def of(self, level: str) -> list[Issue]:
        return [i for i in self.issues if i.level == level]

    @property
    def answer(self) -> str:
        return NOT_USABLE if self.of("not usable") else QUESTION if self.of("question") else NOTES if self.of("note") else DONE

    @property
    def top(self) -> list[Issue]:
        return self.of("not usable") or self.of("question") or self.of("note")

    @property
    def side(self) -> str:
        sides = {i.side for i in self.top}
        return sides.pop() if len(sides) == 1 else ("not known yet" if sides else "")


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", text or "")[:3])


def _channels(root: ET.Element) -> list[ET.Element]:
    """Every channel in the file: the file's root, or channels inside a list."""
    return [e for e in root.iter("channel") if e.find("sourceConnector") is not None and e.findtext("id")]


def _connectors(ch: ET.Element) -> list[tuple[str, ET.Element]]:
    out = [("its source", ch.find("sourceConnector"))]
    return out + [(f"destination \"{c.findtext('name') or '?'}\"", c) for c in ch.findall("destinationConnectors/connector")]


def secret_places(ch: ET.Element) -> list[str]:
    """Where this channel holds a password. The places, never the values."""
    name, places = ch.findtext("name") or "?", []
    for where, conn in _connectors(ch):
        for e in conn.iter():
            value = (e.text or "").strip()
            if e.tag in ("script", "template"):
                if SCRIPT_SECRET.search(value) or URL_SECRET.search(value):
                    places.append(f"channel \"{name}\", {where}, a script")
            elif SECRET_TAG.search(e.tag) and value and not REFERENCE.match(value):
                places.append(f"channel \"{name}\", {where}, the field <{e.tag}>")
            elif URL_SECRET.search(value):
                places.append(f"channel \"{name}\", {where}, an address in the field <{e.tag}>")
    for tag in SCRIPTS:
        value = ch.findtext(tag) or ""
        if SCRIPT_SECRET.search(value) or URL_SECRET.search(value):
            places.append(f"channel \"{name}\", the {tag}")
    return places


def libraries(ch: ET.Element) -> list[str]:
    """Library sets this channel names that are not the engine's own default one."""
    out = []
    for ids in ch.iter("resourceIds"):
        for entry in ids.findall("entry"):
            strings = [s.text or "" for s in entry.findall("string")]
            if strings and strings[0] != DEFAULT_RESOURCE:
                out.append(strings[-1] or strings[0])
    return sorted(set(out))


def point_at_stand_ins(ch: ET.Element, stand_ins: dict[str, str]) -> tuple[list[dict], list[str]]:
    """Change every address of a channel to its stand-in, in place. Returns the addresses found, and why the channel must stay off (if it must)."""
    name, found, stop = ch.findtext("name") or "?", [], []
    ours = set(stand_ins.values())
    for where, conn in _connectors(ch):
        transport = conn.findtext("transportName") or ""
        if where == "its source":
            if transport not in SOURCES_THAT_WAIT:
                stop.append(f"{where} is a \"{transport}\". It fetches from an address, and the check has no stand-in for that kind.")
        elif transport == "TCP Sender":
            host, port = conn.find("properties/remoteAddress"), conn.find("properties/remotePort")
            address = f"{(host.text or '').strip() if host is not None else ''}:{(port.text or '').strip() if port is not None else ''}"
            target = stand_ins.get(address) or (address if address in ours else "")
            found.append({"channel": name, "where": where, "address": address, "stand_in": target})
            if target:
                host.text, port.text = target.rsplit(":", 1)
            else:
                stop.append(f"{where} sends to an address with no stand-in.")
        elif transport not in ("Channel Writer", "JavaScript Writer"):
            stop.append(f"{where} is a \"{transport}\". The check has no stand-in for that kind of connection.")
        for e in conn.iter("script"):
            _script(e, f"{where}, a script", name, stand_ins, found, stop)
    for tag in SCRIPTS:
        e = ch.find(tag)
        if e is not None:
            _script(e, f"the {tag}", name, stand_ins, found, stop)
    return found, stop


def _script(e: ET.Element, where: str, channel: str, stand_ins: dict[str, str], found: list[dict], stop: list[str]) -> None:
    text = e.text or ""
    for address in sorted(set(URL.findall(text)) | set(IP4.findall(text))):
        target = stand_ins.get(address, "")
        found.append({"channel": channel, "where": where, "address": address, "stand_in": target})
        if target:
            text = text.replace(address, target)
        else:
            stop.append(f"{where} holds an address with no stand-in.")
    if OPENS.search(text):
        stop.append(f"{where} opens its own connection. A program can't see where to.")
    e.text = text


def check(files: list[Path], stand_ins: dict[str, str] | None = None) -> Result:
    stand_ins, result = stand_ins or {}, Result(files=len(files))
    add = lambda *a, **k: result.issues.append(Issue(*a, **k))  # noqa: E731
    roots: list[tuple[str, ET.Element]] = []
    if not files:
        add("not usable", "FILE-MISSING", FILE, "", "No settings file came.", "Ask the client for an export of their channels.")
    for path in files:
        data = path.read_bytes()
        if not data.strip():
            add("not usable", "FILE-EMPTY", FILE, path.name, f"{path.name} is empty: 0 channels.", f"Ask the client to export {path.name} again.")
            continue
        text = data.decode("utf-8", errors="replace")
        looks_like_export = bool(re.search(r"<(channel|list|serverConfiguration)\b", text[:4000]))
        if data[:4] in (b"PK\x03\x04", b"%PDF") or "\x00" in text[:4000]:
            looks_like_export = False
        try:
            root = ET.fromstring(text)
        except ET.ParseError as e:
            if looks_like_export:
                add("not usable", "SETTINGS-CUT-OFF", FILE, path.name, f"{path.name} starts like a channel export and stops at line {e.position[0]}. It is not whole.",
                    f"Ask the client to export {path.name} again. Nothing was loaded.")
            else:
                add("not usable", "SETTINGS-NOT-AN-EXPORT", FILE, path.name, f"{path.name} is not a channel export from the engine.",
                    "Ask the client for the channel export (an XML file), made with the engine's own \"Export\" button.")
            continue
        chans = _channels(root)
        if not chans:
            add("not usable", "SETTINGS-NOT-AN-EXPORT", FILE, path.name, f"{path.name} can be read, and it holds no channel.",
                "Ask the client for the channel export (an XML file), made with the engine's own \"Export\" button.")
            continue
        roots += [(path.name, c) for c in chans]

    places = [(f, p) for f, c in roots for p in secret_places(c)]
    if places:
        by_file = sorted({f for f, _ in places})
        add("not usable", "SETTINGS-HOLD-PASSWORDS", FILE, ", ".join(by_file),
            f"Passwords are still in the settings: {len(places)} place{'s' if len(places) != 1 else ''}, in {', '.join(by_file)}. We did not load, copy or read out any of them.",
            f"On this PC, delete {', '.join(by_file)} now. Then ask the client for an export with the passwords taken out.",
            local=sorted(f"{f}: {p}" for f, p in places))
    if result.of("not usable"):
        return result            # nothing of these files is kept or loaded

    newer = sorted({c.get("version", "") for _, c in roots if _version(c.get("version", "")) > _version(OUR_NEWEST)})
    if newer:
        n = sum(1 for _, c in roots if c.get("version", "") in newer)
        add("question", "SETTINGS-NEWER-VERSION", OURS, ", ".join(sorted({f for f, c in roots if c.get("version", "") in newer})),
            f"{n} channel{'s come' if n != 1 else ' comes'} from engine version {', '.join(newer)}. Our newest engine is {OUR_NEWEST}. An older engine may read a newer export wrongly.",
            f"Decide: get engine {', '.join(newer)} for the copy first, or go on with {OUR_NEWEST} and say so in the report.")
    need = {c.findtext("name") or "?": libraries(c) for _, c in roots if libraries(c)}
    if need:
        add("question", "SETTINGS-NEEDS-LIBRARY", OURS, ", ".join(sorted({f for f, c in roots if libraries(c)})),
            f"{len(need)} channel{'s need' if len(need) != 1 else ' needs'} a library that our copy of the engine does not have. Without it the channel fails at its first message.",
            "Ask the client for the library files, or decide to leave the channel out. The names are in the run's folder.",
            local=[f"channel \"{k}\": {', '.join(v)}" for k, v in sorted(need.items())])
    if result.of("question"):
        return result

    for file, ch in roots:
        found, stop = point_at_stand_ins(ch, stand_ins)
        result.addresses += found
        name = ch.findtext("name") or "?"
        if stop:
            export = ch.find("exportData")
            if export is None:
                export = ET.SubElement(ch, "exportData")
            meta = export.find("metadata")
            if meta is None:
                meta = ET.SubElement(export, "metadata")
            enabled = meta.find("enabled")
            if enabled is None:
                enabled = ET.SubElement(meta, "enabled")
            enabled.text = "false"
            why = " ".join(dict.fromkeys(stop))
            result.stopped[name] = why
            add("note", "NOTE-CHANNEL-STOPPED", FILE, file, f"Channel \"{name}\" was switched off before the load: {why} It was not tested.",
                "Ask the client what that system is. With a stand-in for it, the channel can be tested too.",
                local=[f"{a['where']}: {a['address']}" for a in found if not a["stand_in"]])
        result.channels[ch.findtext("id")] = (name, ET.tostring(ch, encoding="unicode"))
    return result


def alert(result: Result, client: str, run: str, came_in: str) -> dict | None:
    """The mail for a result that needs one. No address and no value is in it (rule P2)."""
    if result.answer in (DONE, NOTES):
        return None
    top = result.top
    passwords = "SETTINGS-HOLD-PASSWORDS" in {i.reason for i in top}
    return {"answer": result.answer, "client": client, "period": "", "came_in": came_in, "wrong": " ".join(i.text for i in top),
            "side": f"{result.side}." + (" The client has nothing to do yet." if result.side == OURS else ""),
            "did": "nothing was loaded into our copy of the engine. " + ("No copy of the files was made." if passwords else "The files are kept as they came."),
            "todo": " ".join(dict.fromkeys(i.ask for i in top)), "reason": " ".join(dict.fromkeys(i.reason for i in top)), "run": run, "scope": "files"}


def main() -> int:
    import argparse
    import json

    ap = argparse.ArgumentParser(description="Look at a client's settings files. Nothing is loaded and nothing is sent.")
    ap.add_argument("folder", type=Path)
    ap.add_argument("--stand-ins", type=Path, default=None, help="a JSON file: the client's address -> our stand-in")
    a = ap.parse_args()
    r = check(sorted(a.folder.glob("*.xml")) or sorted(p for p in a.folder.iterdir() if p.is_file()), json.loads(a.stand_ins.read_text(encoding="utf-8")) if a.stand_ins else {})
    print(f"Answer: {r.answer}." + (f" Whose side: {r.side}." if r.side else ""))
    for i in r.top:
        print(f"- {i.reason}: {i.text}\n  What to do: {i.ask}")
    print(f"{len(r.addresses)} addresses found; {sum(1 for x in r.addresses if x['stand_in'])} point at a stand-in; {len(r.stopped)} channels switched off.")
    return 0 if r.answer in (DONE, NOTES) else 2


if __name__ == "__main__":
    raise SystemExit(main())

"""One real test mail, with made-up content. Only a person starts it, in a real terminal.

    python -m monitor.alerts.real_test --settings <the settings file outside the repo>

This is the only code here that can reach a real mail server. It is kept apart on purpose:

- No other program of ours may import it. It looks at who imports it and refuses. A test proves it.
  The alert service, the watchdog and the review keep their own mail code, which refuses every
  server but the lab's stand-in mailbox and every address that does not end in .test.
- The server, the login and the one allowed address stand in a settings file outside the repo.
  No address stands in the repo. The command has no way to name another address or server.
- It needs a real terminal. It shows the whole mail first and asks the person to type SEND.
- It asks for the app password with hidden input. The password is kept in memory only. It is
  never printed and never stored.
- It uses TLS from the first byte (port 465) and checks the server's certificate and name.
- It sends one mail and writes the time and the result into the outbox.
- It refuses a second mail within 24 hours, any other address, and any mail that is not marked
  as made up.
"""
from __future__ import annotations

import getpass
import json
import smtplib
import ssl
import sys
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

ME = "monitor.alerts.real_test"
OURS = ("monitor", "review", "lab", "audit", "flow", "scripts")     # our own programs. None of them may load this file.


def _who_imports() -> None:
    frame = sys._getframe(1)
    while frame is not None:
        name = str(frame.f_globals.get("__name__", ""))
        if name != ME and name.split(".")[0] in OURS:
            raise ImportError(f"{ME} was asked for by {name}. That is refused: only a person starts it, from a terminal.")
        frame = frame.f_back


_who_imports()

from monitor import clock  # noqa: E402
from monitor.alerts import core  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RECORD = "real-test-mail.jsonl"
PLACEHOLDER = "ADDRESS"
PORT = 465
ONCE_IN = timedelta(hours=24)
MARK = "THIS IS A TEST WITH MADE-UP CONTENT. There is no such client, no such file and no patient."
SUBJECT_MARK = "[MADE-UP TEST] "
BLOCKS = ("sent", "not known", "started")       # earlier results that count as a mail that went out, or may have


class Refused(Exception):
    """Nothing was sent, and no connection was opened."""


def is_terminal() -> bool:
    return bool(sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty())


def load(path: Path) -> dict:
    """Read the settings file. It must lie outside the repo and name one server, port 465, a login and one address."""
    path = Path(path).resolve()
    if path == ROOT or ROOT in path.parents:
        raise Refused("the settings file must lie outside the repo, so that no address of ours can be committed.")
    try:
        s = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refused("the settings file is missing or can't be read.") from None
    if not isinstance(s, dict) or not all(isinstance(s.get(k), str) for k in ("server", "login", "to")):
        raise Refused("the settings file needs a server, a login and one address, each as text.")
    if PLACEHOLDER in (s["login"].strip(), s["to"].strip()):
        raise Refused(f"fill in the settings file first: put your address where the word {PLACEHOLDER} stands.")
    if s.get("port") != PORT or isinstance(s.get("port"), bool):
        raise Refused(f"the port must be {PORT}. That is the port with TLS from the first byte.")
    to = s["to"]
    if not s["server"].strip() or not s["login"].strip() or to != to.strip() or to.count(chr(64)) != 1 or any(ch in to for ch in ", ;<>") or to.startswith(chr(64)) or to.endswith(chr(64)):
        raise Refused("the settings file needs a server, a login and exactly one address.")
    return {"server": s["server"].strip(), "port": PORT, "login": s["login"].strip(), "to": to}


def the_mail(settings: dict, now: datetime) -> dict:
    """The one mail. Its content is fixed here and made up: the shape of a "files not usable" alert, for a client that does not exist."""
    alert = {"answer": "files not usable", "subject": "Files not usable", "client": "000", "period": "October 2026",
             "came_in": f"7 data files and the cover sheet, {core.stamp(now)}.",
             "wrong": "claims.csv ends at row 179. The cover sheet says 359 rows.", "side": "the file.",
             "did": "nothing was reviewed and no report was made. The files are kept as they came.",
             "todo": "nothing. This mail only shows that a mail from our PC arrives and how it reads.", "reason": "FILE-CUT-OFF", "run": "made-up-run-1"}
    subject, body = core.render(alert)
    return {"from": settings["login"], "to": settings["to"], "subject": SUBJECT_MARK + subject, "body": MARK + "\n\n" + body}


def _records(outbox: Path) -> list[dict]:
    try:
        lines = (Path(outbox) / RECORD).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            out.append({"at": "", "result": "not known"})       # a line we can't read counts as a mail that may have gone out
    return out


def check_24_hours(outbox: Path, now: datetime) -> None:
    records = _records(outbox)
    for n, r in enumerate(records):
        if r.get("result") not in BLOCKS:
            continue
        if r["result"] == "started" and n + 1 < len(records) and records[n + 1].get("at") == r.get("at"):
            continue            # that try has its result on the next line. A "started" with no result may have gone out.
        try:
            recent = now - datetime.fromisoformat(r["at"]) < ONCE_IN
        except (KeyError, ValueError, TypeError):
            recent = True
        if recent:
            raise Refused("a test mail went out, or may have gone out, less than 24 hours ago. One mail in 24 hours is the limit.")


def _write(outbox: Path, line: dict) -> None:
    Path(outbox).mkdir(parents=True, exist_ok=True)
    with (Path(outbox) / RECORD).open("a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def tls_connect(settings: dict):
    """TLS from the first byte. The certificate and the server's name are checked against the PC's own list of authorities."""
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return smtplib.SMTP_SSL(settings["server"], settings["port"], context=context, timeout=30)


PASSWORD_LETTERS = 16          # a Google app password: 16 letters, shown in four groups with spaces


def clean_password(password: str) -> str:
    """The password with every kind of space taken out. Refused when it is not 16 letters then. It is never printed.

    A web page can give hard spaces, thin spaces or spaces with no width. All of them go, and so do tabs and line ends.
    """
    import unicodedata

    kept = "".join(ch for ch in str(password or "") if not ch.isspace() and unicodedata.category(ch) not in ("Zs", "Zl", "Zp", "Cc", "Cf"))
    if not kept:
        raise Refused("no password was given.")
    if len(kept) != PASSWORD_LETTERS:
        raise Refused(f"an app password has {PASSWORD_LETTERS} letters. This one has {len(kept)} once the spaces are out. Copy it again from Google's page.")
    if not (kept.isascii() and kept.isalpha()):
        raise Refused(f"an app password has {PASSWORD_LETTERS} letters and nothing else. This one holds a sign that is not a letter. Copy it again from Google's page.")
    return kept


def send_one(settings: dict, mail: dict, password: str, *, outbox: Path, connect=None, now: datetime | None = None) -> str:
    """Send the one mail. Returns "sent", "not sent" or "not known". Every refusal comes before any connection."""
    now = now or clock.get().real_now()
    if mail.get("to") != settings["to"]:
        raise Refused("the mail goes to the one allowed address of the settings file and to no other.")
    if not str(mail.get("subject", "")).startswith(SUBJECT_MARK) or not str(mail.get("body", "")).startswith(MARK):
        raise Refused("the mail is not marked as made up. Only the marked test mail is sent.")
    password = clean_password(password)         # a refusal: nothing is written, so a second try is allowed at once
    check_24_hours(outbox, now)
    record = {"at": now.isoformat(), "server": settings["server"], "to": "the one allowed address"}
    _write(outbox, {**record, "result": "started"})         # on file before anything is tried: a crash from here on counts as "may have gone out"
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = mail["subject"], settings["login"], settings["to"]
    msg.set_content(mail["body"])
    result, error, handed_over = "not sent", "", False
    try:
        smtp = (connect or tls_connect)(settings)
        try:
            smtp.login(settings["login"], password)
            handed_over = True
            smtp.send_message(msg)
            result = "sent"
        finally:
            try:
                smtp.quit()
            except (OSError, smtplib.SMTPException):
                pass
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as e:
        error = type(e).__name__                # the server said no to the mail: it did not go out
    except Exception as e:  # noqa: BLE001  any error at all: before the mail is handed over it did not go out
        error = type(e).__name__                # the class of the error only: its text may repeat the login or the password
        if handed_over:
            result = "not known"                # it broke while the mail was on its way
    _write(outbox, {**record, "result": result, **({"error": error} if error else {})})
    return result


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Send one real test mail with made-up content. Only a person starts this, in a real terminal.", allow_abbrev=False)
    ap.add_argument("--settings", type=Path, required=True, help="the settings file outside the repo: server, port 465, login, and the one allowed address")
    ap.add_argument("--outbox", type=Path, default=core.OUTBOX, help="where the time and the result are written")
    a = ap.parse_args(argv)
    try:
        settings = load(a.settings)
        if not is_terminal():
            raise Refused("this needs a real terminal: a window where you type. It does not run from another program, a pipe or a schedule.")
        now = clock.get().real_now()
        check_24_hours(a.outbox, now)
        mail = the_mail(settings, now)
    except Refused as e:
        print(f"Refused: {e}\nNothing was sent.")
        return 2
    print(f"This is the one mail. It goes through {settings['server']}, port {settings['port']}, with TLS.\n")
    print(f"From:    {mail['from']}\nTo:      {mail['to']}\nSubject: {mail['subject']}\n\n{mail['body']}")
    if input("Type SEND to send this one mail. Anything else stops here: ").strip() != "SEND":
        print("Stopped. Nothing was sent.")
        return 2
    password = getpass.getpass("App password (what you type is not shown): ")
    try:
        result = send_one(settings, mail, password, outbox=a.outbox, now=now)
    except Refused as e:
        print(f"Refused: {e}\nNothing was sent.")
        return 2
    except Exception as e:  # noqa: BLE001  no traceback on the screen: it could show what was typed
        print(f"The program stopped with an error of the kind {type(e).__name__}. Look into {Path(a.outbox) / RECORD} to see whether a try was started.")
        return 1
    finally:
        password = ""           # not kept longer than the one call
    record = Path(a.outbox) / RECORD
    if result == "sent":
        print(f"The mail was sent. The time and the result are in {record}.")
        return 0
    if result == "not known":
        print(f"The line broke while the mail was on its way. Look into the mailbox. The time and the result are in {record}.")
        return 1
    print(f"The mail was not sent. The kind of error is in {record}. If the login failed, check the app password and try again.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

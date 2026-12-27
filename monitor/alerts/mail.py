"""Send one mail to the lab's stand-in mailbox. Nothing here can reach a real mailbox.

Two refusals, both before any connection is opened:
- a server that is not the lab's own (this PC, by its loopback address);
- an address, of the sender or of a receiver, that does not end in `.test`.

`.test` is a name that the internet never resolves (RFC 2606), so even a mistake in the
server's own settings could not deliver such a mail to a person.
"""
from __future__ import annotations

import smtplib
from email.message import EmailMessage

LAB_SERVERS = ("127.0.0.1", "localhost", "::1")
DEFAULT_PORT = 2525
SENDER = "alerts@monitor.lab.test"
WATCHDOG_SENDER = "watchdog@monitor.lab.test"
OWNER = "owner@lab.test"


class MailRefused(ValueError):
    """The mail was not sent, and no connection was opened."""


def allowed(host: str, sender: str, to: list[str]) -> None:
    if host.strip().lower() not in LAB_SERVERS:
        raise MailRefused("the mail server is not the lab's own stand-in mailbox")
    for address in [sender, *to]:
        name = address.strip().lower().rstrip(">").rstrip(".")
        if "@" not in name or not name.endswith(".test"):
            raise MailRefused("an address does not end in .test")
    if not to:
        raise MailRefused("the mail has no receiver")


def send(subject: str, body: str, *, host: str = "127.0.0.1", port: int = DEFAULT_PORT, sender: str = SENDER, to: list[str] | None = None, timeout: float = 5.0) -> None:
    """Raises MailRefused, OSError or smtplib.SMTPException when the mail did not go out."""
    to = list(to) if to else [OWNER]
    allowed(host, sender, to)
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, sender, ", ".join(to)
    msg.set_content(body)
    with smtplib.SMTP(host, port, timeout=timeout) as smtp:
        smtp.send_message(msg)


def sender_for(host: str = "127.0.0.1", port: int = DEFAULT_PORT, sender: str = SENDER, to: list[str] | None = None, timeout: float = 5.0):
    """A function (subject, body) that sends through one server. The refusals are checked on every mail."""
    def go(subject: str, body: str) -> None:
        send(subject, body, host=host, port=port, sender=sender, to=to, timeout=timeout)
    return go

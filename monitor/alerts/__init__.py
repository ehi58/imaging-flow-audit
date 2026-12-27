"""Alerts: what a person hears when a run or a message does not end as "done".

One small module that the billing review and the monitor both use.

core.py      the alert, the outbox, one mail an hour for one reason, retries, the daily mail, the sign of life
mail.py      the mail itself. It refuses every server but the lab's own and every address that does not end in .test
watchdog.py  a separate program with its own way to send. It speaks when the main program is silent
service.py   the loop that keeps the main program's clock ticking
close.py     one command that closes an alert by hand, with a name and a reason
real_test.py one real test mail with made-up content. Only a person starts it. No program of ours may import it

Rule P2 of docs/lab/rules.md holds for every mail: no patient detail, no value from a cell,
and no exam, order or claim number.
"""

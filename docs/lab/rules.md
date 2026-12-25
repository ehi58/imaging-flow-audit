# Lab and monitor: rules

These rules cover everything under `lab/` and `monitor/`. They add to the ground rules in `CLAUDE.md`. They do not replace them.

The lab is a pretend client built from free software in Docker. It uses synthetic data only. The monitor gets a copy of each message and file, tracks every exam against deadlines, and raises an alert when a step is late or missing.

"The owner" below is the person who owns this repo.

## Shared rules

1. Use synthetic data only. No patient data, no client data, and no real facility or company names.
2. The repo is public. Never commit or print a secret. Generate lab passwords into `lab/.env`, which is gitignored. Commit `lab/.env.example` with placeholders only. Keep keys and certificates in `lab/certs/`, also gitignored. Before each commit, scan the staged diff for secrets.
3. Bind every lab port to 127.0.0.1. Nothing may listen on the home network.
4. Send no real messages to people: no email, text, Slack or phone calls. Notifications go to the lab outbox file and the lab status page.
5. Pin every container image to an exact version. Record each image's digest in `lab/IMAGES.md`. Never use `latest`. Prefer official images.
6. Before the first image pull, list each image with its version and download size. Wait for the owner's OK.
7. Don't change system settings without asking the owner. That includes Docker and WSL settings, `.wslconfig`, firewall rules and installs. Give them the exact command instead.
8. Run one heavy job at a time on this PC. Never run the lab while the 24-month pipeline runs. Before a lab run, ask the owner to close Chrome and Brave. Then check free memory, and stop if less than 8 GB is free. Stop the lab when each step ends.
9. Watch delivery and billing, never clinical values. Priority comes from the order's priority field, STAT or routine. Never read a report's findings or an image's pixels to set priority.
10. Don't copy text from the X12 guides into the repo. Don't copy code from OIE, Orthanc or HAPI either. Read their public docs and write your own code.
11. Before you write a billing rule, read its primary source. Cite it in the code and in the scenario card. If you can't reach the source, leave the rule out and list it as open.
12. Write plain-language text in simple sentences. In anything public, don't say "verified." State the denominator, and label the data synthetic.
13. If a test fails, stop and report. Never loosen a test to make it pass. A step is done only when its checks pass on two runs.
14. Notifications carry IDs only: exam, order, claim and facility IDs. Use no names, not even synthetic ones.

## Time rules

The monitor exists to act on time. Build these rules into the core, not on top of it.

T1. Store every time in UTC, with the source's UTC offset. Keep three times for each message: when the event happened (from the message), when the source sent it (MSH-7) and when we received it. Report the gap between them.

T2. All code reads time from one clock module. Nothing else calls `datetime.now()` directly. Unit tests use a simulated clock that can jump forward. Lab runs use the scaled lab clock described below.

T3. Deadlines live in `monitor/config/service_levels.yaml`, set per scenario and priority. Every value is an example that a client can change. Start with the defaults in the scenario table.

T4. Priority follows impact and urgency:
- P1: a STAT delivery item (M01, M02 or M05), or an interface that is down (M03). Acknowledge within 5 minutes.
- P2: a routine delivery item (M01, M02, M04 or M05). Acknowledge within 30 minutes.
- P3: any M09, or a billing item within 14 days of the payer's filing limit. Acknowledge within 1 business day.
- P4: other billing items. Acknowledge within 3 business days.

T5. Warn early. For P1 and P2, send a heads-up at 50% and at 75% of the deadline. Send the breach alert at 100%.

T6. Escalate. If nobody acknowledges an alert in time, move it up the ladder in `monitor/config/escalation.yaml`. The P1 default goes to the on-call person, then to the supervisor after 5 minutes, then to the facility contact after 10 more. Log every step.

T7. Follow through. Until an alert is closed, repeat a reminder every 15 minutes for P1 and every 60 minutes for P2. Send an update on every change of state.

T8. Detect fast. The monitor checks deadlines at least once a second. An alert must fire within 2 real seconds after its deadline passes, at any clock speed. Report the worst case.

T9. Check clocks. At start, compare the host clock with a public time source. Warn if it is more than 2 seconds off. Don't change the system clock. Also warn when a source's sent time is more than 2 minutes ahead of our receive time.

T10. Use calendars. Working hours and time zones come from each facility's settings. Business days skip weekends and the dates in a holiday list.

T11. Watch the watcher. The monitor writes a heartbeat every 60 seconds. A separate watchdog container raises a P1 if two heartbeats are missed. A canary test message travels the full path every 15 minutes. It must arrive within 60 seconds, or M03 fires. Heartbeat, watchdog and canary timers always run on real time, at every lab speed. Business deadlines use the lab clock.

## Double-check rules

D1. Use two sources. A missing-step alert starts as "suspected," based on the first source. The monitor then checks a second, independent source, which each scenario card names. If both sources agree, the alert becomes "confirmed." If the second source shows the step happened, the alert closes as a false alarm, and the report counts it. P1 alerts go out at once, marked "not yet confirmed." For P1, time comes before certainty.

D2. Close the loop. A person can mark an alert "fixed," but only data can close it. The monitor re-checks both sources. If the missing step now exists, the alert closes as "confirmed fixed." If not, the alert reopens and escalates.

D3. Group by root cause. When M03 is open for a channel, alerts on that channel (M02, M04 or M05) attach to it as children. They don't page anyone separately, but they still count in reports.

D4. Keep an audit trail. Keep an append-only log of every alert event, with its time and actor. Events are: created, warned, escalated, acknowledged, marked fixed, confirmed fixed, reopened and closed. Each line stores a hash of the line before it, so any edit shows.

D5. Use a test oracle. For every lab run, compute the expected alerts, warnings and escalations from the fault plan alone, without the monitor's code. Compare them with what the monitor did. A run passes only with zero misses, zero false alarms and zero late alerts.

D6. Run twice. Every scenario test runs with two seeds, and both must pass. Simulated-clock tests must give identical results when repeated.

D7. Do a clean run. A run with every fault switched off must raise no alerts. Heartbeats and canaries are info events only.

D8. Get an independent check. At the end of each paste, start a fresh subagent and tell it not to read `monitor/`. Give it the scenario cards, the fault plan and the raw lab logs. Have it write its own list of expected alerts and compare that list with the monitor's. Report every difference.

## Approved rule changes

P1. Proposed 18 December 2026, approved by Ehi on 19 December 2026, before any run under it. For the engine only: judge its memory in two parts. (a) Heap: force one full collection at the 1-hour baseline and one at the end; live data after the second is not more than 3 MiB over live data after the first. (b) Outside the heap: process memory minus the heap's resident size, held to the rule of 13 December (fitted rise within 5% of its average, or 3 MiB). (c) The address-range reading and the first forced collection are taken at the baseline. The engine keeps its normal settings. Added with the approval: in every memory sample the soak also logs the resident size of the code cache and of each other region labelled at the baseline, and if part b fails the report says which region grew. The 922 MiB ceiling and the 512 MiB heap maximum stay as hard limits. jcmd runs beside the engine from the pinned JDK image, with a small shared `/tmp` volume. No Java option changes, and tracking stays off. Every other container keeps its rule. Reasons, numbers and what it does not promise: `docs/lab/engine.md`, "The engine's rule: two parts". Code: `lab/driver/memrule.py`, `lab/driver/engine_regions.py`.

P2. Asked for by Ehi on 25 December 2026. It is stricter than rule 14, because a mail leaves the house.

- A mail holds no patient detail and no value from a cell. It holds the client's number, file names, column names, row numbers and counts.
- A mail also holds no exam, order or claim number. The list with those numbers stays in the run's folder on the PC.
- Rule 4 stays: no real mail. Mails go to the stand-in mailbox in the lab. The mail code refuses any server except the lab's own, and any address that does not end in `.test`. A test proves both.
- Every alert says whose side the reason is on: "the file", "the client's system", "our side" or "not known yet". If the program can't tell, it says "not known yet".
- Every alert is written to `lab/outbox/` before the mail is tried.

## Proposed rule changes (not agreed)

A rule in this section is a draft. No run is judged by it until the owner approves it. Until then the rule it would replace stands.

None open.

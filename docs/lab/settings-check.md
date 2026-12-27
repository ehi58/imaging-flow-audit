# The sample settings check

Synthetic lab. Not a client system. The client, its engine settings and every message are made up. Everything ran on one PC, on 127.0.0.1 only.

Read `docs/lab/rules.md` first. This page covers `lab/settings_check/`.

## What it is

A settings check answers one question: do the settings of an interface engine do what the owner thinks they do?

We did the whole job once, on a made-up client whose settings we made wrong on purpose:

1. Load a copy of the settings into a test engine in Docker.
2. Send made-up orders and reports through it.
3. Compare what went in with what came out.
4. Make the change on the copy.
5. Test again.

The sample report is in `reports/sample-settings-check/`.

## The made-up client

- A made-up mobile x-ray company. Its engine is Open Integration Engine 4.5.2, the last version a client may still be on. That version has known flaws (`docs/lab/engine-versions.md`). It runs only here, only for these tests.
- Two made-up nursing homes send orders. Home B sends HL7 2.5.1, and HL7 2.3 from an old system. Home D sends HL7 2.8. Reports go back to both.
- Three channels, written for this lab in `lab/settings_check/client/channels.py`:

| Channel | What it does |
|---|---|
| Orders | Takes orders from the homes and writes each one again in the schedule's layout. |
| Reports | Takes reports and writes each one again in the homes' layout. Each report goes to its own home. |
| Notices | When the next system refuses a message, a short notice with IDs only goes to the support desk. |

- Unlike the lab's own four channels, these rebuild each message. A mapping step reads the patient, the exam, the side, the reason, the priority and the time, and writes them again. That is where settings go wrong.
- One small program plays the schedule, the two homes and the support desk (`lab/settings_check/endpoints.py`). It writes down every message it gets. A test run can make it refuse a message or cut a link.
- No image is new. The three images are already pinned in `lab/IMAGES.md`. The memory limits add up to about 1.7 GB.

## The tests came first

The tests were written against the clean channels and committed (`717045e`) before any wrong setting existed. The 28 tests, the plan, the comparison and the settings reader have not changed since. The runner (`check/run.py`) changed once: it reads the time from the lab's one clock. They never read `lab/settings_check/truth/`.

One run sends 69 orders and 20 reports:

- **The 40 orders of the website page**, as the page's own script builds them (`check/website_orders.py` is a pinned copy).
- **29 more orders** in HL7 2.3, 2.5.1 and 2.8: routine and STAT, left and right, with and without a time zone, in January and in July. The schedule refuses two of them, one with AE and one with AR. Some are sent while the link to the schedule is cut.
- **20 reports** in the same three versions: one corrected report, one that a home refuses with three more behind it, and three sent while the link to a home is cut.

There are 28 tests. For every message they ask: did it arrive, once, in order, in time, and does every field say the same? A failing test names the message, the field, what was sent and what arrived.

The settings are also read through the engine's API without sending anything: which channels listen and get no messages, whether old messages are ever deleted, and which version it is, with the known flaws that `docs/lab/engine-versions.md` lists for it. The flaws are read from that page. They are not tested.

`tests/test_settings_check_offline.py` runs in CI with no engine. It shows that the comparison can find something: a perfect run gives no problem, and each of 24 kinds of damage gives its own problem and no other.

## What was planted

Eight wrong settings, one at a time and all together (`truth/planted.py`):

| # | The wrong setting | What it does |
|---|---|---|
| 1 | The priority is read from the old place only (ORC-7) | STAT orders in 2.8 arrive as routine |
| 2 | A time without a zone gets minus five hours all year | Summer times are one hour off |
| 3 | A refused order ends as an error, and nobody is told | The order never arrives |
| 4 | A refused report is sent again without end | Every report behind it waits |
| 5 | Only final reports (F) go through | A corrected report (C) never reaches the home |
| 6 | The side is lost when the exam text is rebuilt | "Left wrist" arrives as "wrist" |
| 7 | A channel that nobody uses still listens | A door that nobody watches |
| 8 | Stored messages are never deleted | Old messages pile up on the server |

Two more settings look odd and are right: a copy of the priority in a note field, and a channel that is switched off with a description that says why.

**Sealed cases.** After the tests were committed, a fresh subagent that had not seen them wrote one different version of each of the eight (`truth/sealed.py`). They are scored apart.

## Results (25 December 2026, synthetic data, two seeds)

Every channel set ran on a fresh engine with an empty database: 31 sets on each of two seeds on engine 4.5.2, and 4 runs on engine 4.7.0. That is 66 runs.

All 66 runs were done twice. CI found that the runner asked the system for the time itself, against time rule T2. The runner now reads the lab's one clock. Only the time source changed. The second pass gave the same results as the first, number for number. The report holds the second pass.

| Check | Result |
|---|---|
| The clean channels, both seeds | 28 of 28 tests pass |
| The eight planted settings, one at a time | 8 of 8 found on both seeds |
| False alarms | 0: no test fails on a control, and no problem row is unexplained |
| The two look-alikes | The tests stay quiet on both |
| All eight together | 12 of 28 tests fail. Every problem row is explained by a planted setting |
| Each change, on the copy | Its own rows go. No row is created. One change uncovers 3 rows that the wrong setting had hidden |
| All eight corrected | 28 of 28 tests pass |
| The corrected channels on engine 4.7.0, both seeds | 28 of 28 tests pass |
| The sealed cases | 6 of 8 found. 2 missed |

**The two misses stay.**

- Sealed case 2 gives a time with no zone its offset from the month. It is wrong only from the second Sunday of March to 31 March, and in the first days of November. The plan's messages are dated January, July and October. No test fails.
- Sealed case 4 sends a refused report again without end for home D only. A run refuses one report, at one home, and the seed picks the home. Seed 1 refuses at home D and finds it. Seed 2 refuses at home B and does not. It counts as missed.

The tests were not changed for either. The score of 6 of 8 stays as it was written on 25 December 2026.

### Added afterwards (25 December 2026, after the sealed cases were scored)

The first plan and the 28 frozen tests are unchanged. A second plan (`check/plan2.py`) sends 20 more messages through the same engine after the first plan: 10 orders and 4 reports with times on both sides of both clock changes of 2026, and one refused report at each home with two reports behind it. Nine more tests judge them (`lab/settings_check/tests_added/`).

These tests were written with the two misses known. They close two gaps. They are not a new score.

| What ran (engine 4.5.2, two seeds, two passes, 80 runs) | Result |
|---|---|
| The right settings, the two look-alikes and the corrected set: 16 runs | 0 added tests fail |
| Sealed case 2 | Found in 4 of 4 runs, by the test on order times |
| Sealed case 4 | Found in 4 of 4 runs. On seed 2 only the added tests find it |
| The eight planted settings and the eight sealed cases | Each is found in 4 of 4 runs by the frozen tests, the added tests, or both |

One run differed. Sealed case 3 on seed 2 failed one extra frozen test in the first pass: two reports "did not arrive". The second pass and three more runs of that set did not show it. The cause is not known yet. Other programs ran on the PC during the first pass.

**Round 2: the one run that differed (25 December 2026).** The cause was not found. The run could not be made to happen again.

- Every observation now holds a log for every message: when the engine took it, when each destination sent it, when the receiver got it, wrote it down, and answered.
- The same set, sealed case 3 on seed 2, ran 10 more times with this log. Nine of them ran while the PC was kept busy on purpose: 32 programs that only use the processor and 2 that read and write the shared folder. A tenth busy run did not start, because less than 8 GB was free. All 10 gave the result of a quiet run. In each, 91 messages came in, 91 were written down, and 91 got their reply. After a cut link, the slowest message arrived 0.94 to 1.22 seconds later. The test allows 10 seconds.
- So a slow PC alone does not explain it.
- A second trial: the receiver took the two reports, closed the link and sent no reply. The engine kept both and sent them again until they were answered. Each was written down once. So a receiver that goes away in the middle of a message does not explain it either.
- What is left: something that happened once and left no trace, because the first pass kept no log for each message. The next time, the log shows on which side a message stopped.

Two changes so that one odd run can't be read as a fault:

- **The check waits for empty queues.** Before it judges, it waits until no queue of the engine holds a message, for at most 30 seconds. At the limit it says "not finished" and names the queues. A run that is not finished is not judged as a fault.
- **A second try.** A test that fails is run a second time by itself, on a fresh engine. A fault is reported only when it fails twice. Both results stay in the result file (`first_try`, `second_try`). A test that failed once and then passed is written down as `failed_once`.

In the lab (engine 4.5.2, seeds 1 and 2, two runs each, 8 runs): the right settings passed 28 of 28 frozen tests and 9 of 9 added tests in 4 of 4 runs, in one try. Sealed case 3 failed its one planted test in 4 of 4 runs, both tries each time, so it was reported. Every run was "finished". No test failed once and passed the second time, so that path is tested with stand-ins only (`tests/test_settings_check_round2.py`). The first lab run of the new code stopped with a program error of ours in this very part. It is fixed, and two tests hold that line now.

### No way out, and the client's files as received (25 December 2026)

- The engine, its database and the stand-ins run on a network with no route out. A "door" container passes the PC's connections inward. A stand-in "live system" sits on a network of its own.
- `python -m lab.settings_check.way_out` runs three steps. Open, on purpose: one message arrived at the "live system" (1 of 1). Shut: 0 arrived, the engine had no default route, and it held the message in its queue. Then the client's files as received: 5 addresses found, 4 pointed at stand-ins, the one channel with no stand-in switched off and not deployed, 28 of 28 frozen tests pass, and 0 connections at the "live system". All eight claims held on two runs (seeds 1 and 2). Round 2 added two claims: in the shut network the copy can't look up an outside name (`example.com`), while it can look up an inside one; and the door, which has a way out, can look that name up (the control). This is the fault of CVE-2024-29018 (Moby advisory GHSA-mq39-4gv4-mvpx: a container on an internal network could still send name look-ups out). It is fixed in Docker 25.0.5, 26.0.0 and 23.0.11. The PC runs Docker 29.10.1, and the result file holds the version. All ten claims held on four runs (seeds 1 and 2, two runs each).
- `python -m lab.settings_check.check.files <folder>` answers for files that can't be used. `docs/lab/bad-data.md` has the table.

**The website page's numbers hold on the real engine.** Orders in: 18 routine, 6 STAT in 2.5.1, 6 STAT in 2.8, 1 refused, 1 with no time zone, 8 behind a cut link. STAT orders that come out as STAT, of 6 in 2.8 and 6 in 2.5.1:

| Setting | 2.8 | 2.5.1 |
|---|---:|---:|
| Today: the old place only | 0 | 6 |
| First try: the new place only | 6 | 0 |
| Second try: the new place first, then the old one | 6 | 6 |

The first try also turned 14 STAT orders in 2.3 and 2.5.1 into routine in one run (the page's 6, and 8 of the other orders).

## What the run found out about the engine

- **Removing a channel that holds stored messages can hang.** On engine 4.5.2, an API call to remove a channel waited more than 60 seconds. Its `DROP TABLE` waited on one of the engine's own idle database sessions. The check does not remove channels any more. Every channel set starts on a fresh engine with an empty database.
- **After a cut link comes back, the queue drains in order.** The backlog arrived about one second after the link was back, before any newer message.
- **A reply step runs for AE and for AR.** Both were told to the support desk by the clean channels.

## Running it

The lab itself must be down: both use ports 8443, 6661 and 6662. Close Chrome and Brave first. Each start checks that 8 GB of memory is free.

| Command | What it does |
|---|---|
| `python -m lab.settings_check.lab up` | Starts the made-up client on engine 4.5.2 with the clean channels. `--engine 4.7.0` picks the newer engine. |
| `python -m lab.settings_check.lab down` | Stops it and deletes its data. |
| `python -m lab.settings_check.full_run --seed 1` | Every channel set on a fresh engine. It sends the first plan, then the added plan. About 50 minutes a seed for all sets. The client must be down first. `--only clean,wrong-1` runs some sets. |
| `python -m lab.settings_check.way_out` | Proves the copy has no way out, with a control. About 6 minutes. The client must be down first. |
| `python -m lab.settings_check.truth.score` | Scores both seeds against the truth. |
| `python scripts/build_sample_settings_check.py --from-runs` | Writes `reports/sample-settings-check/` from the result files. |

Results go to `lab/run/settings-check/`, which is not committed. Generated passwords are in `lab/run/settings-check/.env`, which is never printed.

## What it does not show

- It is one made-up client with three channels. A real engine has many more, and settings this check has never seen.
- It runs on a copy. It does not watch a live system.
- It reads delivery fields only. It does not read a report's findings.
- The known flaws are a list read from a page. Nothing was tested for them.

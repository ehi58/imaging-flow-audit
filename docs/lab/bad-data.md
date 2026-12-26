# Bad data, and when we break

Synthetic data only. Every file, message and mail in this page is made up. No mail leaves the PC.

The owner asked on 25 December 2026: what is the worst data a client could send, and how would we know? This page says what the programs do now. The numbers are in "Results" at the end.

## Every run ends with one answer

| Answer | What happens | Mail |
|---|---|---|
| Done | The report is made. | Counted in the daily mail. |
| Done, with notes | The report is made. The first tab of the workbook, "This run", lists every note, question and answer. | Counted in the daily mail. |
| A question first | No report until a person answers. | At once. |
| Files not usable | No report. | At once: which file, which rows, which column, and what to ask the client. |
| Our side failed | No report. The last report stays as it was. The client's files are kept. | At once: which step. |
| Silence | The main program stopped. | From the watchdog, a separate program. |

Every answer that is not "done" says whose side the cause is on: **the file**, **the client's system**, **our side**, or **not known yet**. The program never guesses. If it can't tell, it says "not known yet".

The answers come from fixed rules. The same bad file gives the same answer every time. No AI is in this.

## Files (the billing review)

`python -m review.intake <folder>` looks at the files and does nothing else. `python -m review.run <folder> --client 003 --out <report folder> --state <state folder>` does a whole run. The file check comes before any billing check.

**The cover sheet.** The client adds one small file, `about-these-files.csv`. It says the period, the day the bills run to, the number of rows in each file and the total of the allowed amounts. With it, a file that was cut off can't pass. A missing cover sheet is a question. `docs/export-layout.md` has the layout.

**The word list.** Each client has a folder with `words.csv`. It says what their words mean, such as "Completed" for "finished". A word that is not in the list is never dropped and never guessed. It is a question. The answer is stored with who gave it and when, and it counts for the next month too.

**A question and its answer.** Some things may be true, such as a month where few exams were billed. The program asks. One command stores the answer:

```
python -m review.answer <client folder> "HOME-FEW-BILLED:claims.csv:home 5" go-on --who Ehi --period 2026-10-01
```

`answers.csv` keeps the question, the answer, who gave it and the date. An answer about a month counts for that month only.

**Patient details.** A column of names, birth dates, or numbers shaped like a Social Security number or a Medicare number makes the files not usable. The answer names the column and a count. It never shows a value. The files are copied nowhere, and the answer says to delete them. The shape of a Medicare number is from CMS, "Understanding the Medicare Beneficiary Identifier (MBI) Format" (cms.gov/medicare/new-medicare-card/understanding-the-mbi.pdf): 11 characters, digits in places 1, 4, 7, 10 and 11, letters in places 2, 5, 8 and 9, and never the letters S, L, O, I, B or Z.

**No half results.** A report is written into a temporary folder and put in place in one move. An old report is never mixed with a new one. A run that was cut off, by a power cut for example, is found at the next start and reported as "our side failed".

**The one-page answer.** `can-we-use-these-files.pdf` is one page for the client: yes, not yet, or no, with what to change. It works on the blank exports with no review.

**A limit.** The check can't find a name inside a sentence, such as in the reason for an exam. The one-page answer says so.

**Speed.** Look-ups go through an index. 20,160 exams take under a minute on the Windows PC, with the same findings as before.

### Reasons

A reason is a short code. The mail ends with it: "Reason FILE-CUT-OFF. Run 2026-12-01-003-1."

- Not usable: `FILE-MISSING`, `FILE-EMPTY`, `FILE-NOT-CSV`, `FILE-SWAPPED`, `FILE-NO-HEADINGS`, `FILE-NO-ROWS`, `FILE-CUT-OFF`, `FILE-MORE-ROWS`, `TOTAL-DIFFERS`, `FILE-OTHER-PERIOD`, `ROW-WRONG-LENGTH`, `PATIENT-DETAILS`, `DATE-IMPOSSIBLE`, `DATE-IN-FUTURE`, `DATES-OUTSIDE-PERIOD`, `EXAM-NO-DATE`, `NUMBER-TWICE`, `NUMBER-UNREADABLE`, `AMOUNT-UNREADABLE`, `AMOUNT-NEGATIVE`, `UNITS-ZERO`.
- A question: `COVER-SHEET-MISSING`, `COVER-SHEET-INCOMPLETE`, `COLUMN-UNKNOWN`, `WORD-UNKNOWN`, `SUPPLIER-UNKNOWN`, `DATE-FORMAT-UNSURE`, `CLAIMS-DONT-MATCH-EXAMS`, `FEW-EXAMS-BILLED`, `HOME-FEW-BILLED`.
- A note: every code that starts with `NOTE-`, such as `NOTE-SEPARATOR`, `NOTE-TITLE-LINES`, `NOTE-MONEY-FORMAT`, `NOTE-TOTAL-ROW` and `NOTE-NO-PRICE`.
- Our side: `PRICES-MISSING`, `PRICES-NOT-USABLE`, `CHECK-FAILED`, `DISK-FULL`, `REPORT-IN-USE`, `RUN-CUT-OFF`, `SUMMARY-TOO-LONG`, `FILE-SYSTEM-ERROR`, `PROGRAM-ERROR`.

The three numbers the file check uses to ask whether the files fit together: under 95% of the claim lines name an exam in the files; under 80% of the finished exams were billed or invoiced; a home with five or more exams has under half of them billed. In the sample month they are 260 of 260, 175 of 180, and 20 of 22 for the lowest home.

## The mail

One small module, `monitor/alerts/`, serves the billing review and the monitor.

A mail has plain words and always the same five parts:

```
Subject: Files not usable: client 003, October 2026

What came in:  7 data files and the cover sheet, December 1, 9:12 AM.
What is wrong: claims.csv ends at row 179. The cover sheet says 359 rows.
Whose side:    the file.
What we did:   nothing was reviewed and no report was made. The files are kept as they came.
What to do:    ask the client to export claims.csv again. A message you can send is in the run's folder.

Reason FILE-CUT-OFF. Run 2026-12-01-003-1. Alert 000001. Every time in this mail is New York time.
```

A mail that asks a question has two short sentences under "What to do". The command stands alone on the last line:

```
What to do:    send the client the message from the run's folder. Store each answer with the command below, with the question's name from that folder.

Reason FILES-DONT-FIT. Run 2026-12-01-003-1. Alert 000002. Every time in this mail is New York time.

python -m review.answer <the client folder> "<question>" "<answer>" --who <you>
```

For "files not usable" and "a question first", the run's folder also holds `message-for-the-client.txt`. A person sends it. The program never does.

**What a mail may hold** (rule P2 in `docs/lab/rules.md`). The client's number, file names, column names, row numbers and counts. No patient detail, no value from a cell, and no exam, order or claim number. Those stay in the run's folder on the PC (`details.csv`, or `details.log` for messages).

**No real mail.** `monitor/alerts/mail.py` refuses every server except this PC, and every address that does not end in `.test`. Both refusals are tested, with no connection opened. Only two files of the programs can send mail at all, and a test checks that too. A third file, `monitor/alerts/real_test.py`, is a script for one real test mail that only a person starts (see "One real test mail" below). The lab's mailbox, `lab/services/mailbox.py`, keeps every mail as a file and delivers none.

How the mail behaves:

- Every alert is written to `lab/outbox/` before the mail is tried.
- The mail server is down: the mail is tried again after 1, 5 and 15 minutes. Then it is "not delivered", and the watchdog says so.
- The same reason for the same client within an hour is one mail with a count. A thousand bad messages are one mail.
- When the problem is gone, one mail says so.
- A daily mail comes at 7:00 AM New York time: files, messages, runs and open alerts. It comes on quiet days too. A day without it is a sign in itself.
- The main program writes a sign of life every minute. After two missing ones the watchdog sends a mail. The watchdog is a separate program with its own sender. If the watchdog stops, the main program says so.
- The PC slept or was off: at the next start a mail says from when to when nobody watched. Then everything that came due in that time is handled.
- A run of the review writes its process number and a sign of life into its folder, and renews it every 20 seconds. The alert service looks at the runs' folders once a minute. After two minutes with no sign of life, one mail says "our side failed" and names the step. A run that hangs with its sign of life still renewed is not seen this way.
- A client file that is open in another program on our PC is "our side failed", and the mail names the file.
- The watchdog's subject says since when the main program is silent.
- Every time in a mail is New York time, also the time in "What came in". Each mail says so in its last line.
- One command closes an alert by hand: `python -m monitor.alerts.close 000012 --who Ehi --why "The client will send new files."` The number is in the mail. `python -m monitor.alerts.close list` shows the open ones. One short mail says who closed it. The reason is free text, so it stays in the outbox on the PC.

A busy program, such as the listener, raises an alert by writing one small file into `lab/outbox/incoming/` (the spool). It never waits for a mail server.

## Messages (the monitor)

The monitor gets a copy of each message. Its answer must never slow down or block the client's own traffic. Nothing is dropped in silence.

| What comes | What the listener does |
|---|---|
| Two different messages with the same number | Keeps both. Marks the second. Alert. The same message again is a duplicate, also when only its sent time differs. |
| A message with no end mark | Reads the next one right. Reports the first as cut off. It holds at most 5 MB, and after 30 seconds with no more bytes it frees the memory and closes the link. |
| No patient line, no order line, no exam line, or no time that can be read | Keeps it. Marks it "can't be used", with the reason. Alert. |
| A time more than a day ahead, or more than a year back | Keeps it. Marks it. Uses our own time of receipt for the deadline. |
| Plain text, an empty message, no message number, other separators | Refuses it (AR), as before. Counts it. Alert. |
| A type or an HL7 version we did not plan for | Keeps it. Counts it as "not watched". No deadline is guessed. The daily mail shows the count. |
| Letters that can't be read | Keeps it, with a note that says how many. |
| A whole message over 5 MB | Refuses it, with the reason. Alert. |
| Our database is down | Answers AE, as before, so the sender keeps the message. The alert needs no database. One mail says when it is back. |

"Whose side" for a message that was cut off is "not known yet". It can be the client's system or the link between us.

## Settings files (the settings check)

`python -m lab.settings_check.check.files <folder>` looks at a client's channel exports before anything is loaded.

| What comes | Answer |
|---|---|
| Not an export, cut off, or empty | Files not usable. |
| Passwords still in the settings | Files not usable. The answer names the places, never the values. Nothing is copied. It says to delete the file. |
| An export from a newer engine than ours (4.7.0) | A question, on our side. |
| A channel that needs a library we don't have | A question, on our side. |
| An address with no stand-in | Done, with notes. That channel is switched off before the load, with the reason. |

**Every address points at a stand-in.** The check lists every address in the settings. A person fills in a table: the client's address, and our stand-in for it. A channel is switched off when its address has no stand-in, when its source fetches from somewhere, when it uses a kind of connection the check has no stand-in for, or when a script holds an address or opens its own connection.

**No way out.** The copy of the client's engine runs on a network with no route out (`lab/settings_check/compose.yaml`). A small "door" container passes the PC's connections inward. `python -m lab.settings_check.way_out` proves it with a control: a stand-in "live system" that the engine reaches when the network is opened on purpose, and can't reach when it is shut.

**What a program can't see.** An address that a script builds from parts when it runs. That is why there are two layers: the check, and the shut network.

## Running it on the PC

```
python -m lab.services.mailbox            the stand-in mailbox, on 127.0.0.1:2525. Open lab\run\mailbox\index.html to read it.
python -m monitor.alerts.service          the main alert program: one tick a second
python -m monitor.alerts.watchdog         the watchdog: a separate program
python -m review.run <folder> --client 003 --out <report folder> --state <state folder> --mail
```

The lab's listener writes its alerts into `lab\outbox` by itself when the lab is up.

## What a program can't see

- A name inside a sentence.
- A file that is wrong and still adds up: the right number of rows, the right total, and the wrong month's prices, for example.
- A message that is well formed and says the wrong thing.
- An address that a script builds when it runs.
- Its own silence. That is why the watchdog is a separate program. If the PC is off, nothing on the PC can say so. The mail about it comes at the next start.

## Results (25 December 2026, synthetic data)

The plan with every case and the answer it must get is `tests/bad_data/cases.py`. It was committed before the code (commit `24bb5bf`). No test was loosened.

| Cases in the plan | Number | Result |
|---|---:|---|
| Files (4 of them harmless controls) | 66 | 66 get their answer, on two seeds |
| Faults on our side | 12 | 12 |
| Messages | 24 | 24, and 24 again on the real listener in the lab, twice |
| Settings files | 8 | 8 |
| All | 110 | 110 |

Each case is checked for five things: the answer, the side, the reason with its file, rows and column, the mail in the stand-in mailbox, and that the mail holds nothing rule P2 forbids. For the last one, every mail is searched for every patient, exam, order, trip and claim number of the run.

Controls: the good month and the three harmless copies give "done" and no mail except the daily one. The sample month still gives 47 findings, $1,533.44, $2,360.58 and $1,318.03. The committed sample is the same byte for byte.

**Before and after.** "Before" is the trial of the same day on the code of `main`.

| | Before | After |
|---|---|---|
| 34 bad file copies | 9 stopped and named the file. 14 stopped with no usable reason. 11 ran to the end with wrong numbers and no warning | Each of the 34 is in the plan. Each gets its planned answer with the file, rows and column |
| 21 bad messages | 5 got an error reply. 2 lost an order while the sender heard "OK" | Nothing is dropped in silence. Each gets its planned answer |
| A message with no end | 26 MB held in memory, no limit | At most 5 MB, and the link closes after 30 seconds of silence (30.1 s and 30.2 s in the lab) |
| The program dies halfway | A new workbook beside an old summary | The last report stays whole. The next start reports the cut-off run |
| 3,600 exams | 43 seconds | 20,160 exams in under a minute |
| Mail | None | One mail with five parts, to the stand-in mailbox |

**The sealed cases.** A separate AI agent that had seen no test and no code wrote 12 more cases (`tests/bad_data/sealed-cases.md`). They are scored apart (`tests/test_bad_data_sealed.py`).

| | Number | Cases |
|---|---:|---|
| Found, all of it | 3 of 12 | F1, M2, O3 |
| Right answer, one detail differs | 7 of 12 | F2, F4, F6, M1, M3, O1, O2 |
| Missed | 2 of 12 | F3, F5 |

The two misses stay:

- **F3.** Birth dates sit in an extra column named "comment". The file check left the column out with a note and never looked inside it. The review went on. It should have stopped.
- **F5.** One file lost the leading zeros of its patient numbers. Every file passed by itself. The review went on and gave other findings than the good month, with no word. It should have asked.

Two of the seven differences matter in daily use. A killed program can't send its own mail: the next start of the review finds the cut-off run, and nothing says so before that (O2). And the mail for a locked client file names the step but not the file (O1).

**In the lab.** In 665 normal messages of the lab's own connection tests, the listener raised one alert. It was right: the probe of the encryption test is a report with no patient line.

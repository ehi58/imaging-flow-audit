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

A reason is a short code. The mail names it near its end: "Reason FILE-CUT-OFF. Run 2026-12-01-003-1."

- Not usable: `FILE-MISSING`, `FILE-EMPTY`, `FILE-NOT-CSV`, `FILE-SWAPPED`, `FILE-NO-HEADINGS`, `FILE-NO-ROWS`, `FILE-CUT-OFF`, `FILE-MORE-ROWS`, `TOTAL-DIFFERS`, `FILE-OTHER-PERIOD`, `ROW-WRONG-LENGTH`, `PATIENT-DETAILS`, `DATE-IMPOSSIBLE`, `DATE-IN-FUTURE`, `DATES-OUTSIDE-PERIOD`, `EXAM-NO-DATE`, `NUMBER-TWICE`, `NUMBER-UNREADABLE`, `AMOUNT-UNREADABLE`, `AMOUNT-NEGATIVE`, `UNITS-ZERO`.
- A question: `COVER-SHEET-MISSING`, `COVER-SHEET-INCOMPLETE`, `COLUMN-UNKNOWN`, `WORD-UNKNOWN`, `SUPPLIER-UNKNOWN`, `DATE-FORMAT-UNSURE`, `CLAIMS-DONT-MATCH-EXAMS`, `FEW-EXAMS-BILLED`, `HOME-FEW-BILLED`.
- A note: every code that starts with `NOTE-`, such as `NOTE-SEPARATOR`, `NOTE-TITLE-LINES`, `NOTE-MONEY-FORMAT`, `NOTE-TOTAL-ROW` and `NOTE-NO-PRICE`.
- Round 2 added: `FILES-DONT-FIT`, `FILES-DISAGREE`, `COLUMN-EMPTY` and `TOO-MANY-OF-ONE-KIND` (questions), `FINDING-TWICE` (not usable), `NOTE-WRITING` (a note) and `CLIENT-FILE-LOCKED` (our side).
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
| A time more than 10 minutes ahead (round 3; before, a day), or more than a year back | Keeps it. Marks it. Uses our own time of receipt for the deadline. |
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

## Round 2 (25 December 2026, synthetic data)

Round 1 compared only claims and exams with each other. The other links between the seven files were never looked at. Round 2 looks at all of them.

### The one-column test

One column of one file is changed in one way: moved down a row, sorted by itself, emptied, one value in every row, capitals, zeros lost, a day or a month off, and so on. Or some rows are left out. The cover sheet is filled in from the changed files, so its counts agree. That gives 375 changes for a month. The plan is `tests/bad_data/one_column.py`. It was committed before the code (commit `8ea656a`). The test is `tests/test_bad_data_one_column.py`.

"Silent" means: the review went on, gave other findings than the good month, and said nothing.

| Sample month (375 changes) | Round 1 | Round 2 |
|---|---:|---:|
| Stopped, or asked first | 75 | 256 |
| Same findings as the good month | 145 | 98 |
| Silent | 139 | 21 |
| Silent, with 10 or more untrue findings | 73 | 0 |
| Program error | 16 | 0 |

| Second seed (375 changes) | Round 1 | Round 2 |
|---|---:|---:|
| Stopped, or asked first | 74 | 257 |
| Same findings as the good month | 142 | 98 |
| Silent | 138 | 20 |
| Silent, with 10 or more untrue findings | 71 | 0 |
| Program error | 21 | 0 |

Fewer changes give the same findings now. That is meant: a column in capitals, for example, was read in silence before and is a question or a note now.

### What the file check does now

- **Shared numbers.** Every number that two files share is looked up in the other file. Too few hits is one question. It names both files, the column and the counts: "reports.csv and exams.csv, column exam_number: 30 of 180 finished exams have a report in reports.csv. In a good month it is at least 98%." When zeros at the front, capitals, spaces or dashes explain the misses, the question says so.
- **The same exam, the same facts.** The files must agree on the patient, the day, the trip, the home, the payer, the side and the exam. When many rows disagree, it is one question, not a hundred findings.
- **Empty columns.** A column that is empty more often than in any good month is a question, with the count.
- **Too many of one kind.** When one billing check flags far more exams than in any good month, the run asks first: "128 findings of one kind for 180 finished exams: 'A billed exam has no signed report' (check E09). In a good month it is at most 3. Either a file is short or a column is wrong, or this is really so." The answer `go-on` counts for that month only.
- **Small differences in writing.** Hard spaces, double spaces and long dashes are read as normal ones, with a note.
- **Extra columns and text columns.** The check looks inside every column that is not ours and inside each free-text column. A date more than ten years back, "DOB" or "born" with a date, a phone number, an email address, and the two number shapes make the files not usable. The answer names the column and a count, never a value.
- **No program error from a bad file.** The 16 and 21 errors of round 1 are now a question or "files not usable", and the answer names the file's side.

Every limit is set from 64 good months. `docs/lab/bad-data-limits.md` lists each limit beside its measured range. A test measures the months again and compares.

**No false alarm.** 32 good months with no planted mistake and 32 with the sample's 47 planted mistakes get no question. The look-alikes and the three harmless copies still get "done". The sample month still gives 47 findings, $1,533.44, $2,360.58 and $1,318.03, and the committed sample is the same byte for byte.

**A fault this showed in our own checks.** With one chest x-ray code taken out of our price list, five checks read "not an x-ray" and the sample month gave 109 findings in place of 47. The new question about too many findings of one kind showed it. The checks no longer guess (`docs/error-catalog.md`).

### What is still silent, by name

Each of these gives fewer than 10 untrue findings, on both seeds. The list is `STILL_SILENT` in `tests/bad_data/one_column.py`. A test fails when a silent change is not in it.

| File | Column | Change | Why a program can't see it |
|---|---|---|---|
| orders | order_date | moved down one row; sorted by itself | Every order is still dated on or shortly before its exam. A day that is a little off is possible in itself. |
| orders | reason | moved down one row; sorted by itself; first value in every row | Free text. No other file says which reason belongs to which order. |
| orders | order_status | moved down one row; sorted by itself | Under 5% of the rows change. A limit tight enough to see that would also ask about a real month with three odd rows. |
| exams | status | moved down one row; sorted by itself; first value in every row | The same: 3 of 183 rows are not "finished". |
| coverage | skilled_stay_start | one day earlier; one month earlier | A skilled stay that starts earlier is possible in itself. No other file holds the stay. |
| claims | claim_number | leading zeros lost | No other file holds claim numbers. The findings are the right ones. They show each claim number as the file writes it. |
| claims | units | moved down one row; sorted by itself; first value in every row | One line of 359 has more than one unit. |
| claims | status | moved down one row; sorted by itself; first value in every row | Under 5% of the rows change. |
| home_invoices | (rows) | the last fifth missing; every tenth row missing, and the cover sheet agrees | A shorter file whose cover sheet agrees looks like a month with fewer invoices. The review lists those exams as never billed, which is what the files say. |

### The second set of sealed cases

After the code was committed, a separate AI agent that had seen no test and no code wrote 12 more cases: 8 about files, 2 about messages, 2 about our side (`tests/bad_data/sealed-cases-round2.md`). Its text was committed before any case was run. The cases were run once (`tests/test_bad_data_sealed_round2.py`). The first score stays as it was written.

| | First set (round 1) | Second set (round 2) |
|---|---|---|
| Found, all of it | 3 of 12: F1, M2, O3 | 2 of 12: F12, F13 |
| Right answer, one detail differs | 7 of 12: F2, F4, F6, M1, M3, O1, O2 | 8 of 12: F7, F8, F9, F10, F14, M5, O4, O5 |
| Missed | 2 of 12: F3, F5 | 2 of 12: F11, M4 |

The two new misses stay:

- **F11.** A birth date sits in an extra row of the cover sheet. The check reads the cover sheet for its known rows and never looked at the extra one. The review went on. It should have stopped.
- **M4.** An order uses `#` between its fields in place of `|`. HL7 allows that. The listener refused it as "not an HL7 message". Round 1 chose that answer on purpose, and the key says it is wrong.

The eight differences, in short: a note gives no count (F7) or no column (F8). A question comes for another reason than the key's (F9: the rows that moved into the next month, not the mismatch of the two files). A cut file stops as "a date that can't be read", not as "cut off" (F10). An unknown word is laid at the client's system, where the key says the file (F14). One "solved" mail goes out where the key wants none (M5). The mail for a full disk names the step and not the folder (O4). A cut-off price list of ours stops the run as a program error and the mail does not name the price list (O5).

Two cases could not be built to the letter. O4 asks for a full virtual disk. Making a disk changes the PC's settings, so the write got "no space left" instead. M5 asks to stop our database. The listener got a stand-in store that was down for the first send.

Round 2 closed four cases of the first set, each with an ordinary test of its own: F3 and F5 (the file check), O1 and O2 (the alerts).

### One real test mail

`monitor/alerts/real_test.py` sends one real mail with made-up content. It is prepared. It was not used: no mail was sent.

- No program of ours can import it. It looks at who imports it and refuses. A test proves it for the alert service, the watchdog and the review.
- The server, the login and the one allowed address stand in a settings file outside the repo. The command can name no other address and no other server.
- It needs a real terminal. It shows the whole mail first and asks for the word SEND.
- It asks for the app password with hidden input. The password is kept in memory only.
- It uses TLS from the first byte (port 465) and checks the server's certificate and name.
- It writes the time and the result into the outbox. It refuses a second mail within 24 hours, any other address, and any mail that is not marked as made up.

Every refusal is tested with no connection opened. The sending is tested against the stand-in mailbox only (`tests/test_real_test_mail.py`).

## Round 3 (27 December 2026, synthetic data)

Round 3 took 87 more cases that a second reader had tried, and 45 cases from three people who know the work. All data is made up.

### The 87 cases

52 are files and 35 are messages. Before round 3, 26 of them broke: 15 files and 11 messages.

| Set | Cases | Broke before | Break now |
|---|---|---|---|
| Files | 52 | 15 | 0 |
| Messages | 35 | 11 | 0 |

The second reader's own script still prints 2 breaks for the files. Both are months of a year we have no prices for. They now end as "our side failed", reason `NO-PRICES`, and no report is made. The script counts only a question or "files not usable" as a stop.

What the review does now, on top of rounds 1 and 2:

| The fault | What the review does |
|---|---|
| The month is in a year or a state we have no price list for | Our side failed, `NO-PRICES`. It names the state and the month. No report |
| No state is set for the client | Our side failed, `CLIENT-STATE-MISSING` |
| A price list was cut off, or its rows or its total differ from the register | Our side failed, `PRICES-CUT-OFF` |
| A price of one code changes inside the month | Since round 4: each line gets the price of its own day, and the month is reviewed |
| A nursing home that `homes.csv` does not place in a county (round 4) | A question, `HOMES-NOT-PLACED`. It names how many homes. No price area is guessed |
| Three or more paid Medicare lines do not carry the price of our list | A question, `AMOUNTS-DONT-FIT-PRICES`. It says what it looks like: the trip fee of another state, the amounts paid, the charges, lost modifiers, another code |
| Two or more cancelled exams have a signed report | A question, `FILES-DISAGREE` |
| A letter our summary can't draw (an accent, another alphabet) | Done, with a note. The summary shows the plain letter or a question mark. No crash |
| A control character in a cell | Done, with a note. The character is left out |
| A cell longer than 5,000 letters | A question, `CELL-TOO-LONG` |
| NULL, N/A or a dash where a cell should be empty | Done, with a note. It is read as empty |
| A date with a time, or a date in words | Read as its day. A time zone in the file and none in the client's settings is a question |
| A name or a birth date in the patient number, or in an extra row of the cover sheet | Files not usable, `PATIENT-DETAILS` |
| Two files with the same content | A question, `FILE-TWICE` |
| A cell that starts with =, + or @ | Written into the workbook as text. No cell of the workbook is a formula |
| The cover sheet names another client than the run was started for | Files not usable, `COVER-OTHER-CLIENT`. Whose side is not known yet |
| The folder with the files can't be reached | Our side failed, `FOLDER-NOT-FOUND`. It is not blamed on the client |

The prices come from a register of price lists, `data/billing-review/price-lists.csv`. It names each list, its state, its source, its row count and its total. Each price has a first day and a last day. The client's state and time zone stand in the client's settings. Today the register holds one list: Florida, 2026.

What the listener does now:

| The message | What the listener does |
|---|---|
| Other separators in MSH-1 and MSH-2 | Reads it as the message says. A note says so. This closes sealed case M4 |
| Two orders in one message | Sees both, each with its own priority, in a note. The message is watched by the stricter one |
| A cancelled order (ORC-1 is CA or OC, HL7 table 0119) | Keeps it as "cancel". It is not an order to watch |
| A changed order (ORC-1 is XO) | Keeps it as an order, with a note |
| Two messages in one frame | Reads each by itself and keeps both. One mail, `MESSAGES-IN-ONE-FRAME`. An error for one of them is the answer for the frame |
| A zero byte inside | A final no (AR). The message is to blame. Before, we answered "our side failed" and the sender would send it again for ever |
| The sender's clock is more than 10 minutes ahead | Keeps it and tells a person. The deadline counts from our time of receipt |
| A time that can't be read | Keeps it, with a note that names the field and not its content |
| Bytes with no start mark | Counts them. Three in one hour give one mail, `BYTES-WITH-NO-START-MARK` |
| A test message on the live link (MSH-11 is T or D, HL7 table 0103) | Keeps it as "test", marks it and tells a person. It is not an order to watch |

The message cases run in tests with a stand-in database. The zero byte and the other message cases are also in the lab's test, on the real listener and the real database (`lab/tests/test_bad_messages.py`).

### The second one-column test

The second reader's one-column test changes one column at a time: 543 faults on one seed and 538 on the other. Before, 4 of them gave 10 or more untrue findings and the answer "done": the status of the exams moved up five rows, every twentieth modifier empty (both seeds), and one claim code in ten swapped with another row's. Now none does. Two limits became counts for this. They are in [bad-data-limits.md](bad-data-limits.md). No good month of the 64 gets a question from them.

### Three people who know the work

Three fresh agents wrote 15 cases each: a biller at a mobile x-ray company, an interface analyst at a chain of nursing homes, and a night operator of our own service. They saw no test, no code and none of our lists. Their texts are in `tests/bad_data/three_people/`, word for word. They were committed before any case was run. Each case was run once. The scorers are `tests/bad_data/score_biller.py`, `score_interface.py` and `score_night.py`. No rule was tuned to a case.

| Who | Cases | Got the answer that was written | Stopped or spoke, but in another way | Serious on the first run | Not run |
|---|---|---|---|---|---|
| The biller | 15 | 10 | 5 | 0 | 0 |
| The interface analyst | 15 | 11 | 3 | 1 | 0 |
| The night operator | 15 | 8 | 0 | 5 | 2 |

"Serious" means a wrong number with no word, a lost order, a patient detail in a mail or a report, or a crash. The six serious ones are fixed and pinned in `tests/test_bad_data_round3_three_people.py`:

- I8. A test message on the live link was kept as a live STAT order, with no word.
- N2. A second run that started in the same moment crashed and gave no answer.
- N6. A cover sheet that names another client was reviewed, and a report was made.
- N9 and N15. After the PC slept, or after its clock was set forward, a run that was alive was reported as cut off, and its half-made report was cleared away.
- N13. A folder on a drive that is not there was blamed on the client.

The interface analyst's cases are judged on what the listener does: the reply, what is kept, the kind, the priority, the times and the notes. The monitor has no step yet that joins a result to its order. So it raises no late alert, and none can be false.

### What can wait, and why

| Case | What happens | Why it can wait |
|---|---|---|
| B1: a take-back line with an amount below zero | Closed in round 4: the take-back and its paid line cancel each other out, with a note. A take-back with no paid line stays a question | |
| B4: a patient with two payers at the same time | Closed in round 4 for Medicare with Medicaid: Medicare counts first, with a note. Any other two payers stay a question | |
| B9: three late bills of the month before | Closed in round 4: they are left out, with a note and a count. More than one line in ten stays a question | |
| B11: a skilled stay with a start and no end | Closed in round 4: the stay goes on until the last day of the period, with a note | |
| B15: the claims carry other patient numbers | A question first, not "files not usable" | No report is made either way |
| B3, B10, N14: the side that is named | "The client's system" or "the file", where the writer wanted another side | The answer is right. Only the side differs |
| I7: 500 orders come nine hours late | All are kept, each with its own time. No mail says they came late | No order is lost. The gap is kept for each message |
| I9: a routine order is changed to STAT | Both messages are kept. A note says it is a change. Nothing joins it to the first one | No step counts orders yet |
| I15: a priority code that is not on the list | Counted by the client's setting (STAT, the stricter one), with a note. No mail | The stricter deadline is used |
| An order that names no priority | Counted by the client's setting, with a note. The analyst expected "routine" | The note says so. The setting is the client's |
| N9: the clock is set forward by four minutes | One mail says nobody watched for four minutes | A word too many, not a word too few |
| N5: 500 alerts in a minute | 7 mails in the hour. The full counts in a later mail were not checked | No flood |
| N8: the PC's time zone is changed | Not run. It needs a system setting changed | A test proves each time is New York time whatever zone the program is given |
| N10: the disk is truly full | Not run. Sealed case O4 plays it with a write that fails | That case ends as "our side failed", `DISK-FULL` |
| A price of one code changes inside the month | Closed in round 4: each line gets the price of its own day | |
| Only Florida 2026 is in the register | Closed in round 4 for Florida, Texas, Oklahoma and New York, 2026 and 2027, by price area. New York has no trip fee for 2027 yet | Every other state or year ends as `NO-PRICES` |

## Round 4, part 3: what the biller asked for (27 December 2026)

The cases stand in `tests/bad_data/round4/cases.md`. They were written and committed before the code. Each ran once on two made-up months (seeds 20261222 and 5). All data is made up.

| What | Cases | Got the answer that was written first |
|---|---|---|
| (a) A paid line and the line that takes it back | 6 | 6 of 6, on both months |
| (b) Late bills of the month before | 5 | 5 of 5, on both months |
| (c) Medicare and Medicaid for one patient on one day | 5 | 5 of 5, on both months |
| (d) A skilled stay with no last day | 4 | 4 of 4, on both months. A fifth case was added after the run: see below |

What the review does now:

- **A take-back.** A line with an amount below zero cancels one paid line of the same patient, day, exam, trip, code, modifiers, units and payer with the same amount above zero. Both lines are left out. The note gives the count. A take-back with no such line is a question, as before. If nothing was billed again, the exam is listed as never billed. That is true.
- **Late bills.** A claim line with a day before the period is left out when its exam and its trip are in none of the files. The note gives the count. It stays a question when the exam or the trip is in our files, when the day is after the period, or when more than one line in ten is late.
- **Medicare and Medicaid.** Medicare counts first. A Medicaid line is set aside when Medicare was billed for the same exam, day and code. It is not a second bill and it is not held against Medicare's price. Any other two payers on one day are a question.
- **A skilled stay with no last day.** It goes on until the last day of the period. A last day with no first day is a question. The first code let an emptied column pass as open stays. The one-column tests of round 2 found that: 3 changes on each of two months gave untrue findings with only a note. Now more than one stay in ten with no last day is a question (`STAYS-NO-END`), and the answer go-on reads them as open stays. This is case S5.

Limits. We read "Medicare counts first" as the biller's rule for this review. No source was read for it in this session. A take-back is matched by amount, so a take-back of a part of a payment stays a question.

## Round 4, part 3b: what was ordered against what was done (27 December 2026)

Made-up data only. Nothing in this part opens an image. The review compares words in records: the order, the exam record, the bill and, when the file has the column, the side in the report.

### The side test, before and after

An outside script plants one mistake in each exam that has a side, in five made-up months, and counts how many the review names. "Before" is the code of round 3.

| What was planted | Before | After | Named by |
|---|---:|---:|---|
| A. The bill names the other side | 98 of 100 | 100 of 100 | E02 |
| B. The exam record names the other side | 98 of 100 | 100 of 100 | E02, and E27 for 99 |
| C. The order names the other side | 0 of 100 | 99 of 100 | E27 |
| D. The order names another body part | 0 of 72 | 71 of 72 | E27 |

The one exam that C and D miss is the same exam. Its order is already dated after the exam, and E25 names it. E27 stays silent for an exam that E04 or E25 names: the order itself is the open question there. The miss stays in the table.

A finding of E27 says that two records don't agree. It never says that the wrong side was x-rayed. It has no amount and is in no total. The next step is to look at the side marker on the image and then to correct the record that is wrong. Nobody changes the date on an order.

### An exam billed twice with one second mistake

Before, 14 of 17 such cases ended as "files not usable" (`FINDING-TWICE`) with no report: two bills for one exam carried the same second mistake, and the check listed the exam twice. Now each check gives one finding for the exam and lists both bill lines. The outside script ran 23 cases. None ended as `FINDING-TWICE`. `FINDING-TWICE` stays for any other double listing, such as mixed-up columns.

One older test changed what it expects, and says so: a month where every bill carries one supplier number now ends as a question, "too many findings of one kind". It still gets no report.

### What stayed the same

- The sample month: 47 findings, $1,533.44, $2,360.58 and $1,318.03.
- The 64 good months give no finding and no question.
- The one-column tests of rounds 2 and 3, on two seeds each: no change gives 10 or more untrue findings with the answer "done", and no change that was a stop or a question before became silent. The tests that hold this are `tests/test_bad_data_one_column.py` and `tests/test_bad_data_round3_columns.py`.

### The hold-out of E27

Written after the check was frozen: the order was changed on the day of the exam, and the order in force names the other side. Caught, on one made-up month. The same person wrote the check and the hold-out, so this is one example and not a recall figure.

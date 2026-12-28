# Round 5: the cases, written before the code

Made-up data only. Every case changes a good made-up month, or the sample month. Each case names what the
program must answer. The cases were written on 28 December 2026, before any code of round 5.

## Part 1. The client's rules (`rules.csv` in the client's folder)

| Case | What is in the files | What the program must answer |
|---|---|---|
| R1 | Five finished exams have no bill. `rules.csv` names each one: `never-billed,exam,<number>`. | No finding "never billed" for them. The sample month has its 47 findings and its three amounts again. Each rule is named in the summary and in the workbook, with its count |
| R2 | The same five exams, and no `rules.csv` | Five more findings, as today. This is the positive control |
| R3 | `never-billed,home,<a home>`. No exam of that home has a bill | E17 and E18 are silent for that home. The summary says how many exams, in the client's words |
| R4 | `never-billed,exam,<number>`, and that exam has a paid bill | One finding: "You told us that you never bill this exam. There is a bill." |
| R5 | `never-billed,code,<a code>`, and one exam with that code has a bill | The same finding for that exam. The other exams with the code are silent |
| R6 | `leave-out,home,<a home>` on a month with planted mistakes at that home | No finding for that home. The findings of the other homes are the same. The summary names the rule and the count |
| R7 | `leave-out,payer,<a payer>` | No finding for an exam of that payer. A trip shared with another payer keeps its finding |
| R8 | `leave-out,code,<a code>` | No finding for an exam with that code |
| R9 | A rule that fits no exam of the month | Done, with a note that names the line of the rule |
| R10 | Rules that take out more than one finished exam in ten | A question first. An answer `go-on` for the month lets the review go on |
| R11 | The first run shows a finding. Then the client adds a rule that would take it out | The finding stays in the list, with the client's reason, name and day. Its amount stays in its total |
| R12 | The same rule, and the finding was never shown before | The finding is taken out, and the rule is named with its count |
| R13 | `rules.csv` holds an unknown word in the column `rule` | Our side failed. The text names the line. It holds no value from a cell |
| R14 | `rules.csv` holds an unknown word in the column `what`, an empty value, or no name or day | Our side failed, with the line |
| R15 | No `rules.csv`, or one with headings only | As today. The sample month is unchanged |
| R16 | A whole home is never billed, with the rule | The file check does not ask "few exams billed" for that home |

## Part 1b. Two small things in E27

| Case | What is in the files | What the program must answer |
|---|---|---|
| S1 | The order and the bill name the left side. Only the exam record names the right side | One finding, from E27: "The order and the bill name the left side. Only the exam record names the right side." E02 is silent for that exam |
| S2 | The order and the exam record name the left side. Only the bill names the right side | One finding, from E02, as today |
| S3 | The order names the left side. The exam record and the bill name the right side | One finding, from E27, with today's words |
| S4 | The order names no side. The exam record says right, the bill says left | One finding, from E02, as today |
| S5 | The order is for both sides. One exam, of the left side. No other finished exam of that patient covers the right side | One finding: "The order is for both sides. The records show the left side only." |
| S6 | The order is for both sides. Two finished exams under it, one for each side | No finding |
| S7 | The order is for both sides. One exam with the side "both" | No finding |
| S8 | The order is for both legs (code 93970, or 93925). The exam done is one leg (code 93971, or 93926) | The finding of S5 |
| S9 | The order is for both legs, by its code. Two finished one-leg exams, left and right | No finding |

## Part 1c. The side, for every kind of exam

| Case | What is in the files | What the program must answer |
|---|---|---|
| T1 | The exam record says left or right. No line of the bill for that exam names a side | No finding. One note with the count: "12 bills for one hand, hip or leg don't name the side." The three amounts don't change |
| T2 | The same exam, and one line of its bill names the side | No note for that exam |
| T3 | An exam with no side (an EKG, a heart ultrasound, a belly ultrasound, a kidney ultrasound, a chest x-ray). The order says left and the record says right | No finding. One note counts the rows that name a side for such an exam |
| T4 | The same exam with a side typed on the order only, or on the exam record only | No finding. The rows are counted in the same note |
| T5 | A side mismatch on an x-ray | The next step says: "Look at the side marker on the image." |
| T6 | A side mismatch on an ultrasound | The next step says: "Look at the side typed on the images." |
| T7 | A side mismatch on an exam of another kind, or of a kind we don't know | The next step says: "Look at the side on the images." |
| T8 | Whether a code has a side | It stands in the table of codes, `data/billing-review/exam-codes.csv`. No check holds a list of codes for it |

## Part 2. Exam names and local codes (`codes.csv` in the client's folder)

| Case | What is in the files | What the program must answer |
|---|---|---|
| C1 | The exams, the orders and the claims carry exam names in place of billing codes. `codes.csv` lists every name | The sample month has its 47 findings and its three amounts. A note says how many names were read from the list |
| C2 | The same, and `codes.csv` is not there | A question first. It says how many rows. No name is guessed |
| C3 | One name differs from a listed name by one letter | A question for that name. It is not read as the listed one |
| C4 | The side stands only inside the name, such as "XR WRIST 3V LT". The side column is empty. `codes.csv` gives the code and the side | The sample month has its 47 findings and its three amounts |
| C5 | A name whose side in `codes.csv` is left, on a row whose side column says right | A question first, with the count of rows |
| C6 | A question about a name is answered with `python -m review.answer` | The answer is stored in `codes.csv` with the name of who answered and the day. The next run reads the name |
| C7 | `codes.csv` holds a line with no code, or with a side that is not ours | Our side failed, with the line |

## Part 3. A test on exams that the client knows (`known.csv`)

| Case | What is in the files | What the program must answer |
|---|---|---|
| K1 | 20 exams: 10 that the client calls right and we find nothing; 9 that both call wrong; 1 that the client calls wrong and we find nothing | Four counts: 10, 9, 0, 1. One line for the exam where we differ. The summary says: "Tested first on 20 exams that you know. We agreed on 19." |
| K2 | No `known.csv` | The summary says nothing about it |
| K3 | An exam number that is not in the month's files | It is listed as not in the files, and it is not counted |
| K4 | `client_says` holds another word than `right` or `wrong` | Our side failed, with the line |
| K5 | The report before and after the test | The same findings and the same amounts |

## Part 4. One page: what we agreed

| Case | What is in the files | What the program must answer |
|---|---|---|
| A1 | A client's folder with the five files | One PDF with the six parts. A second page lists all the words when there are more than five |
| A2 | `first,amount` in `settings.csv` | The workbook's list starts with the largest amount. The findings and the totals are the same |
| A3 | `first` holds another word than `amount`, `home`, `kind` or `date` | Our side failed. The text names the setting |
| A4 | A wish in `wishes.csv` | It stands on the page under "What we can't do yet" |
| A5 | The client says yes. Then `rules.csv` changes | The next run asks first: "The rules changed since the client said yes." A new yes lets it go on |
| A6 | No `agreed.csv` | The run works as today. The first tab of the workbook says that there is no yes on file |

A note on A6, added after the code: the sentence stands on the tab "This run", with the run's other notes. That is the first tab of a client's workbook. A run with no client's folder, such as the sample, has no such tab and stays as it is.

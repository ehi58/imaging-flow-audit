### N1: The PC restarts for an update in the middle of a run
- Set up: The PC clock and Windows time zone are New York. The alert service, the watchdog and the listener start by themselves when the PC boots. The files of client 003 for December 2026 are in `D:\in\003\2026-12`. They are a good set: alone they give "done". The set is big enough that a run works for at least 10 minutes on this PC. The report folder `D:\reports\003\2026-12` holds a report from an earlier good run. Write down the SHA-256 of `billing-review.xlsx` and of `billing-review-summary.pdf`. The state folder is `D:\state`. The client's folder is `D:\clients\003`.
- Do: On January 13, 2027 at 2:10:00 AM start `python -m review.run D:\in\003\2026-12 --client 003 --out D:\reports\003\2026-12 --state D:\state --about D:\clients\003 --mail`. At 2:13:00 AM force a restart with `shutdown /r /f /t 0`. Do not start the review again. Let the PC boot. Note the time when the alert service is up again (about 2:20 AM). Wait until 7:05 AM.
- Why it is hard: A killed run cannot say goodbye, so only the folder of the run can tell what happened, and the service that reads it was also down.
- The right outcome: The run of 2:10 AM gets exactly one answer: "our side failed". The report folder holds the two old files with the same SHA-256 as before, and nothing else. No temporary folder counts as a report. Exactly one mail about the run comes within 4 minutes after the alert service is up. It names client 003 and the step that was working. It says to run again. Exactly one mail says from when to when nobody watched (about 2:13 AM to about 2:20 AM). The daily mail comes once at 7:00 AM and lists the failed run once.
- Whose side: our side
- Must not happen: The run stays "working" for ever and no mail about it comes.

### N2: The scheduled task starts the same run twice
- Set up: Same folders as N1: files in `D:\in\003\2026-12` (a good set, a run takes at least 10 minutes), old report in `D:\reports\003\2026-12` with noted SHA-256 values, state in `D:\state`, client's folder `D:\clients\003`. The alert service and the watchdog run. No review run is working.
- Do: At 1:00:00 AM start the review with the command of N1. At 1:00:03 AM start the very same command again in a second window. Touch nothing. Wait until both processes have ended. Wait until 2:10 AM.
- Why it is hard: Task Scheduler does start a task twice after a missed start, and both runs then build in the same place beside the report folder.
- The right outcome: Each of the two runs ends with exactly one answer. One run ends "done". The other run either waits and then ends "done" with the same content, or it stops at once with "our side failed" and a text that says another run for client 003 is working. The report folder holds exactly one workbook and one summary. Both come from the same run. The workbook opens in Excel with no repair question. The PDF opens. No temporary folder is left beside the report folder. The state folder holds two run folders with different counts. If the second run stopped, exactly one mail says so. In no case more than one failure mail goes out. No mail says "no sign of life" for either run.
- Whose side: our side
- Must not happen: The workbook is from one run and the summary from the other, or one of the two files is broken.

### N3: The workbook is open in Excel
- Set up: Same folders as N1. The files are a new good set that differs from the set of the old report (for example 20 more rows in one CSV file). The old report is in `D:\reports\003\2026-12`. Note the SHA-256 of both old files. At 1:25 AM open `D:\reports\003\2026-12\billing-review.xlsx` in Excel on the PC. Leave it open. Do not open the PDF.
- Do: At 1:30:00 AM start the review with the command of N1. Let it end. Only then close Excel without saving. Wait until 2:40 AM.
- Why it is hard: Excel locks only the workbook, so a careless program swaps the PDF and fails on the workbook.
- The right outcome: The run ends "our side failed". The failed step is putting the report in place. Both old files are still there with the same SHA-256 as before. That holds for the PDF too. Exactly one mail goes out within 5 minutes after the run ended. It names client 003 and the file name `billing-review.xlsx`. It says the file is open in another program, and to close it and run again. No second mail about this run comes in the next hour. No temporary folder is left that looks like a report.
- Whose side: our side
- Must not happen: The new summary lies beside the old workbook.

### N4: The mail server is down for six hours
- Set up: Same folders as N1, with one change: one of the 7 CSV files lacks one column that the review needs. All else is good. The old report is in the report folder with noted SHA-256 values. The alert service and the watchdog run. The watchdog sends through the same mail server. At 11:00 PM on January 12, 2027 stop the mail server (or block its port in the firewall of the PC).
- Do: At 11:30:00 PM start the review with the command of N1. Let it end. Change nothing else. At 5:00:00 AM on January 13 make the mail server reachable again. Wait until 7:10 AM. Count every mail that arrived, with its time.
- Why it is hard: The retry plan ends after 21 minutes, and after that an alert is easily lost or sent five times when the server comes back.
- The right outcome: The run ends "files not usable" at about 11:30 PM. It does so whether a mail can go out or not. Its side is "the file". The old report is unchanged, byte for byte. The alert is tried at about 11:30 PM, 11:31 PM, 11:36 PM and 11:51 PM. Then it is marked "not delivered". The alert service keeps running all night. A person learns of the alert by 7:00 AM at the latest: the daily mail at 7:00 AM says that one alert for client 003 was not delivered and names its reason, the file name and the column name. If the alert itself is also sent after 5:00 AM, it arrives exactly once. The daily mail arrives exactly once.
- Whose side: the file
- Must not happen: The morning mail reads like a quiet night and the alert of 11:30 PM is never seen by anyone.

### N5: 500 alerts in one minute
- Set up: The alert service and the watchdog run. The mail server works. The outbox folder is empty. No alert was raised in the last two hours. Prepare 500 alert files in a side folder, in the form the programs write them: 480 files with the same reason for client 003; 15 files with that same reason for client 007; 5 files for client 003 with 5 other reasons, one each.
- Do: From 3:00:00 AM to 3:00:50 AM copy the 500 files into the outbox folder, 10 files a second, in mixed order. Wait until 7:10 AM. Count the mails with their times.
- Why it is hard: A broken loop on one machine fills a mailbox in a minute, and after that nobody reads the one mail that matters.
- The right outcome: Between 3:00 AM and 4:00 AM at most 7 alert mails go out: one for each pair of client and reason. The mail for client 003 with the common reason shows a count. The mail for client 007 shows a count. The 5 single reasons each get their own mail and are not buried in the big group. By the daily mail at 7:00 AM at the latest, the counts 480 for client 003 and 15 for client 007 are told. All 500 files are gone from the outbox or marked as handled. The service still ticks and writes its sign of life every minute. The watchdog sends nothing.
- Whose side: not known yet
- Must not happen: More than 7 alert mails arrive in that hour.

### N6: The folder holds another client's files
- Set up: Folders as in N1. The old report of client 003 is in `D:\reports\003\2026-12` with noted SHA-256 values. Empty `D:\in\003\2026-12`. Copy into it a good December set of client 007: the 7 CSV files and the cover sheet. The cover sheet names client 007. The file names are the usual ones. Client 003 is in Florida. Client 007 is in another state.
- Do: At 12:40:00 AM start the review with the command of N1, so with `--client 003` and `--about D:\clients\003`. Let it end. Wait until 1:45 AM.
- Why it is hard: The files are well formed and every check passes, so only the cover sheet shows that they belong to someone else.
- The right outcome: The run does not end "done" and not "done, with notes". It ends "a question first" or "files not usable". No report is made. The old report of client 003 is unchanged, byte for byte. Exactly one mail goes out. It names client 003 and says that the cover sheet names another client. It asks which is right. It holds no cell value and no patient detail. Its side is "not known yet", because the wrong upload and the wrong command look the same from here.
- Whose side: not known yet
- Must not happen: A report for client 003 is made from the files of client 007, priced with the Florida list.

### N7: The price list on the PC is an old one
- Set up: Folders as in N1. The files are a good December set of client 003 in Florida. Every exam day is between December 1 and December 31, 2026. At least 5 rows lead to a finding that has a price. On the PC, take away the newest Florida price list, so that the newest one left covers exam days up to November 30, 2026 only. This is the state of a PC that missed the last update. The old report is in the report folder with noted SHA-256 values.
- Do: At 1:10:00 AM start the review with the command of N1. Let it end. Wait until 2:15 AM.
- Why it is hard: An old copy of the program or of its lists runs with no error, and the money figures are just a little wrong.
- The right outcome: The run does not end as a plain "done". It ends "our side failed" with the old report unchanged, or it ends "done, with notes" and the report says plainly how many findings have no price and that no Florida price list covers December 2026. No finding of a December exam is priced with the November list. Exactly one mail goes out. It names client 003, the step, the count of rows or findings without a price, and what to do: install the current price list and run again. Its side is "our side".
- Whose side: our side
- Must not happen: A report with totals in dollars from the wrong price list, sent as "done".

### N8: Someone set the PC to Pacific time
- Set up: Folders as in N1. The setting of client 003 says Florida and America/New_York. The files have the fault of N4: one CSV file lacks one needed column. The alert service, the watchdog and the listener run and are not restarted in this case. The last daily mail came at 7:00 AM New York time on January 12.
- Do: At 9:00:00 PM New York time on January 12, 2027 change the Windows time zone of the PC to Pacific time. The clock on the screen now shows 6:00 PM. Restart nothing. At 1:15:00 AM New York time on January 13 (the PC shows 10:15 PM, January 12) start the review with the command of N1. Let it end. Wait until 10:30 AM New York time. Then set the time zone back.
- Why it is hard: A remote helper changes the time zone to read a log, and every time that the PC computes itself moves by three hours.
- The right outcome: The run ends "files not usable". Exactly one mail about it goes out. Every time in it is New York time: about 1:15 AM on January 13. Neither 10:15 PM nor January 12 appears in it. The run folder is found by the alert service as usual. The daily mail comes exactly once, at 7:00 AM New York time. No daily mail comes at 10:00 AM New York time. No mail says that nobody watched for three hours. No run is reported for "no sign of life". The watchdog sends nothing.
- Whose side: the file
- Must not happen: A mail gives a Pacific time with no word of it, or the daily mail comes twice or three hours late.

### N9: The clock is corrected by four minutes during a run
- Set up: Folders as in N1. A good set. A run takes at least 10 minutes. The old report is in the report folder. The PC clock is 4 minutes slow, and automatic time sync is switched off. The alert service, the watchdog and the listener run.
- Do: At 2:00:00 AM by the PC clock start the review with the command of N1. At 2:02:00 AM by the PC clock set the clock forward by 4 minutes in one step (`Set-Date` in PowerShell, as administrator). Do not sleep or restart the PC. Let the run end. Wait one hour.
- Why it is hard: The time sync fixes a slow clock in one jump, and every "last seen" stamp is suddenly four minutes old.
- The right outcome: The run ends "done". The report folder holds a new, whole report from this run. No mail says "our side failed". No mail says "no sign of life". No mail says that nobody watched from 2:02 AM to 2:06 AM. The watchdog sends nothing. No alert mail goes out at all. Times in the run folder and in the next daily mail are New York time and are not shown twice.
- Whose side: none
- Must not happen: A healthy run is reported as failed, or reported as failed and then as done.

### N10: The disk is full
- Set up: Folders as in N1. All of them are on drive D: the files, the report folder, the state folder, and the outbox folder of the alert service. A good set. The old report is in the report folder with noted SHA-256 values. At 12:50 AM fill drive D with one big dummy file (`fsutil file createnew D:\fill.bin <size>`) so that 5 MB stay free. The alert service and the watchdog run.
- Do: At 1:00:00 AM start the review with the command of N1. Let it end or stop by itself. Free nothing. At 1:30 AM count the mails. At 1:35 AM delete `D:\fill.bin`. Wait until 2:40 AM and count again.
- Why it is hard: With a full disk the run cannot write its report, cannot write its own alert file, and perhaps cannot write its sign of life.
- The right outcome: The run ends "our side failed". No report is made. The two old files are unchanged, byte for byte. No file of 0 bytes and no part of a workbook lies in the report folder. By 1:30 AM exactly one mail about this run has arrived. It names client 003, the step that failed and the cause: no space on drive D. It says to free space and run again. After the space is freed, no second mail about the same run comes. The same run is not reported once by its own alert and once more as "no sign of life". The alert service is still running at 2:40 AM.
- Whose side: our side
- Must not happen: No mail at all comes, because the alert could not be written to the full disk.

### N11: Leftovers of a crash, then a clean second run
- Set up: Folders as in N1. A good set that differs from the set of the old report. A run takes at least 10 minutes. The old report is in the report folder with noted SHA-256 values. The alert service and the watchdog run.
- Do: At 1:00:00 AM start the review with the command of N1. Watch the folder beside the report folder. As soon as the temporary folder of the run exists there, end the process with `taskkill /F /PID <its process number>`. Note the time. Clean up nothing: the temporary folder and the run folder stay as they are. Wait for the failure mail. At 1:30:00 AM start the same command again. Let it end. Wait until 7:10 AM.
- Why it is hard: The second run meets a half-made report and a run folder that still holds a process number, and both look like work in progress.
- The right outcome: The first run gets exactly one answer: "our side failed". Exactly one mail says so, within 4 minutes after the kill. Until 1:30 AM the old report is unchanged. The second run is not held back by the leftovers. It ends "done". After it, the report folder holds one new, whole workbook and one new summary, both from the second run. Nothing from the leftover temporary folder is in them. The leftover temporary folder is gone or clearly set aside. It is never inside the report folder. No further mail about the first run comes: not at 1:30 AM and not after 2:03 AM, when the hour is over. The daily mail at 7:00 AM lists two runs for client 003: one failed, one done. Each is listed once.
- Whose side: our side
- Must not happen: The second run ends "done" with a report that contains parts made by the first run.

### N12: The operator logs off and the alert service dies with the session
- Set up: The watchdog runs as a task of the system account. The listener runs as a Windows service. The alert service does not: the operator started `python -m monitor.alerts.service` by hand in a console window of their own session at 6:00 PM. No review run is working. The mail server works. The night is quiet.
- Do: At 12:05:00 AM the operator logs off from Windows (Start, Sign out). Windows ends the console window and the alert service with it. Nobody logs on until 6:05:00 AM. At 6:05 AM log on and start the alert service again in the same way. Wait until 7:10 AM. Count the mails with their times.
- Why it is hard: A program started in someone's session dies at log off with no error, and then the watcher is silent for the whole night.
- The right outcome: The watchdog sends its first mail between 12:07 AM and 12:10 AM. It says the alert service gives no sign of life since about 12:05 AM. It says what to do. In the six hours until 6:05 AM the watchdog sends at most one reminder an hour. It does not send one mail a minute. After the start at 6:05 AM the missing time is told once: the alert service did not watch from about 12:05 AM to about 6:05 AM. This is told in a mail of its own or in the daily mail. The daily mail comes exactly once at 7:00 AM. The listener was never down, and no mail claims that it was.
- Whose side: our side
- Must not happen: 360 watchdog mails, one for each minute of the night.

### N13: The files are on a network drive that the task cannot see
- Set up: The client's files are on a share of our own file server. In the operator's session the share is mapped as drive Z, and the files are in `Z:\in\003\2026-12`. The review is started by a scheduled task that runs under another account, "whether a user is logged on or not". In that account drive Z does not exist. The report folder, the state folder and the client's folder are on drive D as in N1. The old report is there with noted SHA-256 values.
- Do: At 2:00:00 AM the task starts `python -m review.run Z:\in\003\2026-12 --client 003 --out D:\reports\003\2026-12 --state D:\state --about D:\clients\003 --mail`. Let it end. Wait until 3:05 AM.
- Why it is hard: A missing drive letter looks just like a client who sent nothing, and the mail then blames the client.
- The right outcome: The run ends "our side failed". The failed step is finding or reading the folder with the files. No report is made. The old report is unchanged, byte for byte. Exactly one mail goes out. It names client 003 and says that the folder cannot be reached from this PC. It says what to do: check the drive or use the full network path, and run again. Its side is "our side". "Not known yet" is also fair. The mail does not say that files are missing from the client. It does not say "files not usable".
- Whose side: our side
- Must not happen: A mail says that the client did not send the 7 files.

### N14: One file was cut off in the middle of a row
- Set up: Folders as in N1. Start from a good set. Take the biggest of the 7 CSV files. Cut it at 60 percent of its bytes, in the middle of a row, so that the last line has fewer columns than the header and no line end. This is how a copy looks that was stopped by an antivirus scan or a dropped link. The cover sheet and the other 6 files are untouched. The old report is in the report folder with noted SHA-256 values.
- Do: At 3:20:00 AM start the review with the command of N1. Let it end. Wait until 4:25 AM.
- Why it is hard: Most CSV readers take a short last line without complaint, and the review then runs on 60 percent of the month.
- The right outcome: The run does not end "done" and not "done, with notes". It ends "files not usable". "A question first" is also fair. No report is made. The old report is unchanged, byte for byte. Exactly one mail goes out. It names client 003, the file name, the row number of the cut line and the count of rows that were read. It holds no text from the cut row and no patient detail. Its side is "not known yet", because the cut can come from the client's export or from the copy to our PC. It asks for the file again.
- Whose side: not known yet
- Must not happen: A report is made from the rows before the cut and is sent as "done".

### N15: The PC sleeps for 40 minutes during a run
- Set up: Folders as in N1. A good set that differs from the set of the old report. A run takes at least 10 minutes. The old report is in the report folder. The alert service, the watchdog and the listener run. Wake timers are off. The PC clock and time zone are New York.
- Do: At 3:00:00 AM start the review with the command of N1. At 3:05:00 AM put the PC to sleep (Start, Power, Sleep). At 3:45:00 AM wake it with the keyboard. Touch nothing else. Let the run end. Wait until 7:10 AM.
- Why it is hard: At the moment of waking the last sign of life of the run is 40 minutes old, and the check of the service can come before the next sign is written.
- The right outcome: The run goes on after waking and ends "done". The report folder then holds one new, whole report from this run. No mail says "our side failed" for this run. No mail says "no sign of life". Exactly one mail says that nobody watched from about 3:05 AM to about 3:45 AM New York time. The watchdog does not also send "the alert service is silent" for the same 40 minutes. The run is counted once in the daily mail at 7:00 AM, as done. The daily mail comes once.
- Whose side: none
- Must not happen: The run is reported as "our side failed" at 3:45 AM and then finishes and puts a new report in place.

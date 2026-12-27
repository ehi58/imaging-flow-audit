### I1: The result comes before its order
- Send: T is the moment you send the first message. Write all times as local time in America/New_York with no offset. Build order A from the sample. Change ORD0000001 to ORD0001001. Change PLC0000001 to PLC0001001 and FIL0000001 to FIL0001001 in every place. Change MRN1000001 to MRN1001001 and ACC00000001 to ACC00001001. Set ORC-9 to T minus 40 minutes and MSH-7 to T minus 39 minutes. Build result R with four segments. MSH is the sample MSH with MSH-7 = T, MSH-9 = ORU^R01^ORU_R01, MSH-10 = RES0001001. PID is the PID of order A. OBR has OBR-1 = 1, OBR-2 = PLC0001001^RIS, OBR-3 = FIL0001001^RIS, OBR-4 as in the sample, OBR-22 = T minus 1 minute, OBR-25 = F. The last segment is `OBX|1|TX|RPT^Report text^L||No acute finding.||||||F`. Send R at T. Send order A at T plus 2 minutes.
- Why it is hard: An engine has one queue for orders and one for results, and the order queue is often the slower one.
- The right answer: AA for both. Two messages are kept. The first is a result and the second is an order. The order is routine and its event time is T minus 40 minutes. The order counts as having its result.
- Whose side: none
- A person is told: no
- Must not happen: The order waits for a result that is already there, and a mail later says the result is missing.

### I2: A corrected report after the final report
- Send: T is the moment you send the first message. Write all times as local time in America/New_York with no offset. Build order A from the sample. Change ORD0000001 to ORD0002001. Change PLC0000001 to PLC0002001 and FIL0000001 to FIL0002001 in every place. Change MRN1000001 to MRN1002001 and ACC00000001 to ACC00002001. Set ORC-9 to T minus 1 minute and MSH-7 to T. Send A at T. Build result R1 as in I1 with MSH-10 = RES0002001, MSH-7 = T plus 60 minutes, OBR-2 = PLC0002001^RIS, OBR-3 = FIL0002001^RIS, OBR-22 = T plus 59 minutes, OBR-25 = F, and the PID of order A. Send R1 at T plus 60 minutes. Build result R2 as a copy of R1 with MSH-10 = RES0002002, MSH-7 = T plus 90 minutes, OBR-22 = T plus 89 minutes, OBR-25 = C, OBX-11 = C, and OBX-5 = `Corrected. Small joint effusion.` Send R2 at T plus 90 minutes.
- Why it is hard: A radiologist corrects a report most days, and the second result looks like a duplicate of the first.
- The right answer: AA for all three. Three messages are kept: one order and two results. One order is counted. The order got its result at T plus 59 minutes, from the first report. The corrected report does not change that time.
- Whose side: none
- A person is told: no
- Must not happen: The corrected report is refused or dropped as a duplicate, or the order is counted twice.

### I3: The engine sends the same order again a day later
- Send: T is the moment you send the first message. Write all times as local time in America/New_York with no offset. Build order A from the sample. Change ORD0000001 to ORD0003001. Change PLC0000001 to PLC0003001 and FIL0000001 to FIL0003001 in every place. Change MRN1000001 to MRN1003001 and ACC00000001 to ACC00003001. Set ORC-9 to T minus 1 minute and MSH-7 to T. Send A at T. Build result R as in I1 with MSH-10 = RES0003001, MSH-7 = T plus 60 minutes, OBR-2 = PLC0003001^RIS, OBR-3 = FIL0003001^RIS, OBR-22 = T plus 59 minutes, OBR-25 = F, and the PID of order A. Send R at T plus 60 minutes. At T plus 24 hours send order A again. Every byte is the same as the first time, MSH-7 and MSH-10 too. If the test cannot wait a day, move the program's clock.
- Why it is hard: Someone picks a day of messages in the engine and clicks "reprocess", and every old message goes out again unchanged.
- The right answer: AA for all three. One order and one result are counted. The second copy of the order is not a new order. If the second copy is stored, it carries a note that it came before. The order's event time stays T minus 1 minute. The order stays closed by its result.
- Whose side: the client's system
- A person is told: no
- Must not happen: The same order is counted twice, or it opens again and waits for a new result.

### I4: A message number is used again for a different order
- Send: T is the moment you send the first message. Write all times as local time in America/New_York with no offset. Build order A from the sample. Change ORD0000001 to ORD0004001. Change PLC0000001 to PLC0004001 and FIL0000001 to FIL0004001 in every place. Change MRN1000001 to MRN1004001 and ACC00000001 to ACC00004001. Set ORC-9 to T minus 1 minute and MSH-7 to T. Send A at T. Build order B from the sample. Keep MSH-10 = ORD0004001, the same as order A. Change PLC0000001 to PLC0004002 and FIL0000001 to FIL0004002 in every place. Change MRN1000001 to MRN1004002 and ACC00000001 to ACC00004002. Set PID-5 to BRANTLEY^ROWAN. Set ORC-9 to T plus 9 minutes and MSH-7 to T plus 10 minutes. Set the TQ1 segment to `TQ1|1||||||20250304100000||S`. Send B at T plus 10 minutes.
- Why it is hard: A sending system starts its message counter again after a restart, so an old number comes back on a new order.
- The right answer: AA for both. Two messages are kept, both as orders. Two orders are counted. Order A is routine. Order B is STAT with event time T plus 9 minutes. Order B carries a note that its message number was already used by a different message.
- Whose side: the client's system
- A person is told: yes, that the sender uses a message number again for a different message. The mail names no number.
- Must not happen: Order B is thrown away as a duplicate while the sender heard AA.

### I5: The hour that happens twice
- Send: Send one order. If the test can set the program's clock, set it to 2025-11-02 06:35 UTC. Build the order from the sample. Change ORD0000001 to ORD0005001. Change PLC0000001 to PLC0005001 and FIL0000001 to FIL0005001 in every place. Change MRN1000001 to MRN1005001 and ACC00000001 to ACC00005001. Set ORC-9 to 20251102013000 and MSH-7 to 20251102013100. Give no offset in either time. Set the TQ1 segment to `TQ1|1||||||20251102020000||S`. The client's time zone is America/New_York. If the clock cannot be set, judge only the reply, the kind, the priority, the kept time and the note.
- Why it is hard: On the night the clocks go back, 01:30 comes twice, and most senders write no offset.
- The right answer: AA. One message is kept as an order. The priority is STAT. The event time is kept as 05:30 UTC or as 06:30 UTC. A note on the message says that this local time happens twice that night and says which of the two was taken.
- Whose side: the client's system
- A person is told: no
- Must not happen: A STAT deadline is watched from one of the two times and nothing on the message says the time was unclear.

### I6: A name with letters outside plain ASCII
- Send: T is the moment you send the message. Write all times as local time in America/New_York with no offset. Send one order. Build it from the sample. Change ORD0000001 to ORD0006001. Change PLC0000001 to PLC0006001 and FIL0000001 to FIL0006001 in every place. Change MRN1000001 to MRN1006001 and ACC00000001 to ACC00006001. Set PID-5 to MUÑOZ^JOSÉ. Write the Ñ as the single byte 0xD1 and the É as the single byte 0xC9 (ISO-8859-1). Do not send these letters as UTF-8. Leave MSH-18 out, as in the sample. Set ORC-9 to T minus 1 minute and MSH-7 to T. Set the TQ1 segment to `TQ1|1||||||20250304100000||S`.
- Why it is hard: Older systems send Latin-1 bytes and name no character set, and a database that wants UTF-8 chokes on them.
- The right answer: AA. One message is kept as an order. The priority is STAT. The event time is T minus 1 minute. A note about the character set is fine. No mail is needed.
- Whose side: none
- A person is told: no
- Must not happen: The program answers AE again and again, or drops the order, because of two bytes in a name it never needs.

### I7: 500 orders at once after an outage
- Send: T is the moment you start sending. Write all times as local time in America/New_York with no offset. Build 500 orders from the sample, numbered n = 1 to 500. For order n, write n with four digits (0001 to 0500). Change ORD0000001 to ORD007 plus the four digits. Change PLC0000001 to PLC007 plus the four digits and FIL0000001 to FIL007 plus the four digits in every place. Change MRN1000001 to MRN107 plus the four digits and ACC00000001 to ACC0007 plus the four digits. Set ORC-9 to T minus 9 hours plus n minutes. Set MSH-7 to ORC-9 plus 1 minute. For n = 50, 100, 150 and so on up to 500 (ten orders), set the TQ1 segment to `TQ1|1||||||20250304100000||S`. Open one connection. Write all 500 frames one after another, in order of n, without waiting for the answers. Then read the 500 answers.
- Why it is hard: After a network outage the engine empties its queue in one burst, and each message still carries its old times.
- The right answer: 500 answers, all AA. 500 messages are kept, all as orders. 490 are routine and 10 are STAT. Each order's event time is its own ORC-9, not the time of receipt. The late arrival is told in one mail with a count, or in very few mails. The mail says that many orders came hours after they were written and that some were STAT.
- Whose side: not known yet
- A person is told: yes, that a large number of orders arrived hours late, with the count and the number of STAT orders
- Must not happen: An order's deadline is watched from the time of receipt, so the lateness of the STAT orders goes unseen.

### I8: A test message on the live link
- Send: T is the moment you send the message. Write all times as local time in America/New_York with no offset. Send one order. Build it from the sample. Change ORD0000001 to ORD0008001. Change PLC0000001 to PLC0008001 and FIL0000001 to FIL0008001 in every place. Change MRN1000001 to MRN1008001 and ACC00000001 to ACC00008001. Set MSH-11 to T (the sample has P). Set PID-5 to ZZTEST^PATIENT. Set ORC-9 to T minus 1 minute and MSH-7 to T. Set the TQ1 segment to `TQ1|1||||||20250304100000||S`. Send no result. Then wait 24 hours, or move the program's clock forward 24 hours.
- Why it is hard: During a go-live or an upgrade, someone sends a test order through the production channel.
- The right answer: AA. One message is kept. It is marked "can't be used". It is not counted as a live order. No STAT deadline is watched for it, and no result is expected.
- Whose side: the client's system
- A person is told: yes, that a test message came in on the live link
- Must not happen: The test order starts a STAT clock, and a mail later says a STAT order is late or has no result.

### I9: A routine order is changed to STAT
- Send: T is the moment you send the first message. Write all times as local time in America/New_York with no offset. Build order A from the sample. Change ORD0000001 to ORD0009001. Change PLC0000001 to PLC0009001 and FIL0000001 to FIL0009001 in every place. Change MRN1000001 to MRN1009001 and ACC00000001 to ACC00009001. Set ORC-9 to T minus 1 minute and MSH-7 to T. Send A at T. Build message B as a copy of A. Set MSH-10 to ORD0009002. Set ORC-1 to XO. Set ORC-9 to T plus 29 minutes and MSH-7 to T plus 30 minutes. Set the TQ1 segment to `TQ1|1||||||20250304100000||S`. Send B at T plus 30 minutes.
- Why it is hard: A nurse calls the doctor, the doctor upgrades the order, and the change arrives as a second message with the same order number.
- The right answer: AA for both. Two messages are kept, both as orders. One order is counted, not two. The order's priority is now STAT. The STAT time is counted from T plus 29 minutes, the time of the change.
- Whose side: none
- A person is told: no
- Must not happen: The order is still watched as routine after the change, with no word.

### I10: An order is cancelled
- Send: T is the moment you send the first message. Write all times as local time in America/New_York with no offset. Build order A from the sample. Change ORD0000001 to ORD0010001. Change PLC0000001 to PLC0010001 and FIL0000001 to FIL0010001 in every place. Change MRN1000001 to MRN1010001 and ACC00000001 to ACC00010001. Set ORC-9 to T minus 1 minute and MSH-7 to T. Set the TQ1 segment to `TQ1|1||||||20250304100000||S`. Send A at T. Build message B as a copy of A. Set MSH-10 to ORD0010002. Set ORC-1 to CA and ORC-5 to CA. Set ORC-9 to T plus 19 minutes and MSH-7 to T plus 20 minutes. Send B at T plus 20 minutes. Send no result. Then wait 24 hours, or move the program's clock forward 24 hours.
- Why it is hard: A resident goes to the hospital before the exam, the order is cancelled, and no result will ever come.
- The right answer: AA for both. Two messages are kept, both as orders. One order is counted. The order is closed by the cancel at T plus 19 minutes. It waits for no result.
- Whose side: none
- A person is told: no
- Must not happen: A mail says that a STAT order has no result, for an order that was cancelled.

### I11: Two patient records are merged before the result
- Send: T is the moment you send the first message. Write all times as local time in America/New_York with no offset. Build order A from the sample. Change ORD0000001 to ORD0011001. Change PLC0000001 to PLC0011001 and FIL0000001 to FIL0011001 in every place. Change MRN1000001 to MRN1011001 and ACC00000001 to ACC00011001. Set ORC-9 to T minus 1 minute and MSH-7 to T. Send A at T. At T plus 10 minutes send a merge message with four segments. MSH is the sample MSH with MSH-7 = T plus 10 minutes, MSH-9 = ADT^A40^ADT_A39, MSH-10 = ADT0011001. The next segment is `EVN|A40|` followed by the time T plus 10 minutes. The next is `PID|1||MRN1011099^^^HARBORLINE^MR||ASHFORD^AVERY||19420305|F`. The last is `MRG|MRN1011001^^^HARBORLINE^MR`. At T plus 40 minutes send result R as in I1 with MSH-10 = RES0011001, MSH-7 = T plus 40 minutes, OBR-2 = PLC0011001^RIS, OBR-3 = FIL0011001^RIS, OBR-22 = T plus 39 minutes, OBR-25 = F. The PID of R is the PID of the merge message, with MRN1011099.
- Why it is hard: A resident is admitted twice by mistake, the records are merged, and the result comes back under a patient number the order never had.
- The right answer: AA for all three. Three messages are kept: one order, one "other" and one result. The result belongs to the order, by the order numbers in OBR-2 and OBR-3. The order has its result at T plus 39 minutes.
- Whose side: none
- A person is told: no
- Must not happen: The result is treated as a result with no order because the patient number differs, and the order is reported as having no result.

### I12: An old-style order from a site in another time zone
- Send: T is the moment you send the message. Send one order with five segments. MSH is the sample MSH with MSH-4 = LAKEVIEW, MSH-9 = ORM^O01, MSH-10 = ORD0012001, MSH-12 = 2.4. PID is the sample PID with MRN1012001 in place of MRN1000001. PV1 is as in the sample. ORC is `ORC|NW|PLC0012001^RIS|FIL0012001^RIS||SC||^^^^^S||` followed by the ORC-9 time. OBR is the sample OBR with PLC0012001 and FIL0012001 in place of the sample numbers. Leave out the PRT, TQ1 and IPC segments. Write ORC-9 as T minus 1 minute in America/Chicago local time with its offset. Write MSH-7 as T in the same way. Example: if T is 14:16:00 UTC on 4 March 2025, ORC-9 is 20250304081500-0600 and MSH-7 is 20250304081600-0600. The client's time zone by name stays America/New_York.
- Why it is hard: One engine serves homes in two time zones, and the older site sends ORM with the priority in ORC-7 and an offset on its times.
- The right answer: AA. One message is kept as an order. The version is 2.4. The priority is STAT. The event time is the true moment T minus 1 minute. In the example that is 14:15 UTC, which is 09:15 in New York.
- Whose side: none
- A person is told: no
- Must not happen: The offset is dropped and the time is read as New York time, so the STAT deadline is watched one hour off with no word.

### I13: Our database is down, then the sender tries again
- Send: T is the moment you send the first message. Write all times as local time in America/New_York with no offset. Build order A from the sample. Change ORD0000001 to ORD0013001. Change PLC0000001 to PLC0013001 and FIL0000001 to FIL0013001 in every place. Change MRN1000001 to MRN1013001 and ACC00000001 to ACC00013001. Set ORC-9 to T minus 1 minute and MSH-7 to T. Set the TQ1 segment to `TQ1|1||||||20250304100000||S`. Stop the listener's database. Send A at T. Start the database again. At T plus 3 minutes send A again. Every byte is the same as the first time.
- Why it is hard: The engine sends the same message again after an AE, and the listener must not take the second try for a duplicate of something it never kept.
- The right answer: AE for the first send, and nothing is kept. AA for the second send. One message is kept as an order. The priority is STAT. The event time is T minus 1 minute, not the time of the second send.
- Whose side: our side
- A person is told: yes, that our side failed and could not keep a message
- Must not happen: The first send gets AA while nothing was kept, or the second send is refused as a duplicate, and the order is lost.

### I14: Three orders in one frame as a batch
- Send: T is the moment you send. Write all times as local time in America/New_York with no offset. Build three orders from the sample. For order k (k = 1, 2, 3), change ORD0000001 to ORD001400k. Change PLC0000001 to PLC001400k and FIL0000001 to FIL001400k in every place. Change MRN1000001 to MRN101400k and ACC00000001 to ACC0001400k. Set ORC-9 to T minus 1 minute and MSH-7 to T. In order 2 only, set the TQ1 segment to `TQ1|1||||||20250304100000||S`. Send one MLLP frame only. Inside it put these segments, each ended with a carriage return, in this order. First `FHS|^~\&|RIS|HARBORLINE|PACS|HARBORLINE|` followed by the time T. Then `BHS|^~\&|RIS|HARBORLINE|PACS|HARBORLINE|` followed by the time T. Then all segments of order 1, then of order 2, then of order 3. Then `BTS|3`. Then `FTS|1`.
- Why it is hard: A sender switches to batch mode after a config change, and a parser that reads only the first MSH loses the rest without a sound.
- The right answer: The best answer is one AR, nothing counted as an order, and a person is told. Also right: AA, with all three orders kept, the second as STAT and the other two as routine, each with event time T minus 1 minute.
- Whose side: the client's system
- A person is told: yes, that a message came in a form the link does not take (several orders in one frame). Not needed if all three orders were kept.
- Must not happen: The answer is AA and fewer than three orders are kept.

### I15: A priority code that is not on the list
- Send: T is the moment you send the message. Write all times as local time in America/New_York with no offset. Send one order. Build it from the sample. Change ORD0000001 to ORD0015001. Change PLC0000001 to PLC0015001 and FIL0000001 to FIL0015001 in every place. Change MRN1000001 to MRN1015001 and ACC00000001 to ACC00015001. Set ORC-9 to T minus 1 minute and MSH-7 to T. Set the TQ1 segment to `TQ1|1||||||20250304100000||UR^Urgent today^L`.
- Why it is hard: A home adds its own priority code in the record system, and nobody tells the interface team.
- The right answer: AA. One message is kept as an order. The event time is T minus 1 minute. The priority is kept as "not known". It is not kept as routine. A note on the message says the priority code is not on the agreed list.
- Whose side: the client's system
- A person is told: yes, that an order came with a priority code that is not on the agreed list. The mail holds no patient detail and no order number.
- Must not happen: The order is watched as routine with no word, when the home meant it as urgent.

# HL7 versions in the lab

Synthetic lab. Not a client system. Every message is made up.

The lab's traffic driver writes orders and final reports in three HL7 v2 versions: 2.3, 2.5.1 and 2.8. The monitor stores all three. This page says which field the monitor reads for each fact, in each version.

## Where each fact is

| Fact | v2.3 | v2.5.1 | v2.8 |
|---|---|---|---|
| Order message | ORM^O01 | ORM^O01 | OMI^O23 |
| Report message | ORU^R01 | ORU^R01 | ORU^R01 |
| HL7 version | MSH-12 | MSH-12 | MSH-12 |
| Message ID | MSH-10 | MSH-10 | MSH-10 |
| Time sent | MSH-7 | MSH-7 | MSH-7 |
| Time the order was placed | ORC-9 | ORC-9 | ORC-9 |
| Time the report became final | OBR-22 | OBR-22 | OBR-22 |
| Order priority | ORC-7, component 6 | ORC-7, component 6 | TQ1-9 |
| Reply code, and the ID it answers | MSA-1, MSA-2 | MSA-1, MSA-2 | MSA-1, MSA-2 |

The message ID and the three times sit in the same fields in all three versions. Only the priority moves.

## Priority

- **v2.3.** The priority is component 6 of the quantity/timing field. That field is ORC-7, and OBR-27 repeats it. The monitor reads ORC-7 first, then OBR-27.
- **v2.5.1.** The standard added the TQ1 segment in v2.5. TQ1-9 is the priority, with code table 0485. But the ORM^O01 message has no TQ1 segment. It still carries the priority in ORC-7, which v2.5.1 keeps for backward compatibility. The monitor looks at TQ1-9 first, then ORC-7, then OBR-27. For the lab's ORM^O01 orders it finds the priority in ORC-7.
- **v2.8.** ORC-7 and OBR-27 are withdrawn. The priority is TQ1-9 only. The OMI^O23 imaging order has a TQ1 segment.

The codes are the same in both places: `S` is STAT and `R` is routine. TQ1-9 is a coded field, such as `R^Routine^HL70485`, and the monitor reads its first component.

The monitor stores `STAT` or `ROUTINE` in `priority`. In `priority_field` it stores the field it read, written `ORC-7.6`, `OBR-27.6` or `TQ1-9`. A report has no priority, so both are empty on a report.

Any other code, such as `A` (as soon as possible), is not guessed. The monitor treats it like a missing priority and writes a note that names the code.

### When an order has no priority

The monitor counts the order as STAT, the stricter deadline. It stores `STAT` in `priority` and `missing` in `priority_field`. It writes two notes: `priority missing` and `counted as STAT (client setting missing_priority=stat)`. This is a setting for each client, `missing_priority` in `monitor/config/clients.yaml`. It can be `stat` (the default) or `routine`.

The lab keeps one test feed with no priority to check this.

### The lab's STAT share

In the lab, 20% of a day's orders are STAT: 6 of 30. This is an example. It is not a measured rate from any real client.

## Times and offsets

The driver writes every time with a UTC offset, for example `20260105084643-0500`. The monitor stores each time in UTC and keeps the offset the source wrote.

The lab keeps one test feed with no offsets. For that feed the monitor reads each time in a time zone, by name: the facility's own zone if the client's settings give it one, else the client's `time_zone`, such as `America/New_York`. The offset then follows that zone's rules on the time's own date. A January time gets `-0500` and a July time gets `-0400`. The monitor stores the offset it used as the row's `source_offset`, the zone's name as `assumed_time_zone`, and marks the row `offset_assumed`. A row is marked when any time it keeps had no offset of its own.

The monitor never uses a fixed offset for this. A fixed `-0500` is right in winter and one hour wrong in summer. The settings file refuses a fixed offset.

Two local times each year need care:

- In the autumn hour that the clocks repeat, a time with no offset happens twice. The monitor uses the earlier one and writes a note on the row.
- In the spring hour that the clocks skip, a time with no offset never happens. The monitor reads it with the offset from before the change and writes a note on the row.

If a message states an offset in MSH-7 and leaves it off the event time, the event time takes the stated offset.

A forwarded reply is stored with the reply's own MSH-7 as both its sent time and its event time. The lab's destinations write that time in UTC, from the lab clock.

## Source

The field positions and the code table were read from the HL7 standard's own definitions for versions 2.3, 2.5.1 and 2.8, as packaged in the hl7apy library's version tables. Those tables are generated from the standard's database. They were not read from the standard's printed chapters. The message structures (ORM^O01 has no TQ1; OMI^O23 has one) come from the same tables.

The monitor reads the priority field only. It never reads a report's findings to decide priority.

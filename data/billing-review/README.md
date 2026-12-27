# Prices for the billing review sample

`sample-review-fees-florida-2026.csv` holds Medicare's public prices for the
exam codes in the made-up sample month.

- Source: CMS Physician Fee Schedule, 2026, Florida locality 99 (Florida
  outside the Miami and Fort Lauderdale areas), standard conversion factor
  $33.4009. Read on 22 December 2026.
- `whole_exam` is the price of the scan and the reading together. `scan_only`
  is the technical part (modifier TC). `reading_only` is the professional part
  (modifier 26).
- The trip fee (R0070) has no national price. Each Medicare contractor sets
  it. The price here is the one Medicare's Florida contractor has used since
  18 May 2026. A shared trip (R0075) is that price divided by the number of
  x-ray patients on the trip. Six or more patients divide by six.
- The words in `plain_words` are our own. They are not the official code
  descriptors.

Only traditional Medicare has a public price. The review gives no amount for
any other payer.

## The register of price lists

`price-lists.csv` names every price list we hold. Each line says the file, the
state, the source, the number of rows and the total of all its prices. A list
that has another number of rows, or another total, is cut off or changed. It is
never used, and no other list is used in its place.

Each row of a list says the first and the last day it is good for
(`good_from`, `good_through`). A price can change inside a year, so one code
can have two rows with different days. The Florida trip fee here is good from
18 May 2026. We hold no Florida trip fee for the days before that.

The review picks the list by the client's state and by the days of the month's
exams and bills. The state stands in the client's settings (`settings.csv` in
the client's folder, a line `state,<name>`). It is never guessed. With no list
for that state or those days, nothing is reviewed.

`sample-clients.csv` holds the settings of the made-up sample company, client 003.

Today the register holds one list: Florida, 2026.

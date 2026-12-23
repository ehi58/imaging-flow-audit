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

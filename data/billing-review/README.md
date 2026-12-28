# Medicare's public prices for the billing review

Public data only. No patient and no client is in here.

## Which place decides the price

Medicare has more than one price inside a state. Florida has 3 price areas,
Texas 8, New York 5 and Oklahoma 1.

- Source: Medicare Claims Processing Manual (CMS Pub. 100-04), chapter 1,
  section 10.1.1, "Payment Jurisdiction among A/B MACs (Part B) for Services
  Paid Under the Physician Fee Schedule and Anesthesia Services" (Rev. 4473,
  issued 6 December 2019, effective 9 March 2020). Read on 27 December 2026.
- Our summary, in one sentence: the price is the one of the payment area in
  which the service was done, and Medicare finds that area from the ZIP code
  of that place, not from the supplier's office.
- For the trip fee and the set-up fee: the same manual, chapter 13, section
  90.3, "Transportation Component (HCPCS codes R0070 - R0075)" (Rev. 13150,
  issued 11 April 2025, effective 1 January 2025). Read on 27 December 2026.
  Our summary: the trip fee is paid under the same fee schedule, it has no
  national price, and each Medicare contractor sets it for its own area.
  Section 90.3.4 says that one trip is paid once and is divided among all
  patients who were x-rayed on it, whoever pays for them, and that six or
  more patients divide by six.

So an exam gets the price of the nursing home where it was done.

One limit. Medicare goes by the ZIP code. We go by the county, from CMS's
list of counties for each price area. A county is in one price area in these
four states, so the two give the same area.

## The lists

`price-lists.csv` is the register. It names 17 lists, one for each price
area: the file, the state, the area's number and name, its counties, the
source, the number of rows and the total of all its prices. A list that has
another number of rows, or another total, is cut off or changed. It is never
used, and no other list is used in its place.

| State | Price areas | Years | Trip fee |
|---|---|---|---|
| Florida | 3 | 2026 and 2027 | $154.64 until 17 May 2026, $266.22 from 18 May 2026, $272.88 in 2027 |
| Texas | 8 | 2026 and 2027 | $342.37 in 2026, $350.93 in 2027 |
| Oklahoma | 1 | 2026 and 2027 | $308.79 in 2026, $316.51 in 2027 |
| New York | 5 | 2026 and 2027 | $302.00 in 2026. None yet for 2027 |

Where the prices are from, all read on 27 December 2026:

- Exam prices 2026: CMS carrier-specific files, All States 2026, standard
  amounts, updated 29 December 2025.
- Exam prices 2027: CMS carrier-specific files, All States 2027, posted
  17 December 2026, the standard amounts.
- Counties of each area: CMS locality key.
- Trip fee: Medicare's contractor for each state. Florida: First Coast.
  Texas and Oklahoma: Novitas. New York: Wellpoint Federal, 2026 only.

Each row of a list says the first and the last day it is good for
(`good_from`, `good_through`). A price can change inside a year, so one code
can have two rows with different days. Each bill line gets the price of its
own day. A month in which a price changes is reviewed like any other month.

- `whole_exam` is the price of the scan and the reading together. `scan_only`
  is the technical part (modifier TC). `reading_only` is the professional part
  (modifier 26).
- A shared trip (R0075) is the trip fee divided by the number of x-ray
  patients on the trip.
- One exam code, 93926, is held down to Medicare's hospital outpatient price
  by law (Deficit Reduction Act of 2005, section 5102(b)). The lists hold the
  lower price, and the note says so.
- Doctors in some Medicare programs get slightly higher amounts. Those are
  not in here.
- The words in `plain_words` are our own. They are not the official code
  descriptors.

Only traditional Medicare has a public price. The review gives no amount for
any other payer.

## Where a home is: homes.csv

The client's folder holds a small file, `homes.csv`:

    home,state,county
    Home A,Florida,Alachua

The county finds the price area. "All other counties" is what is left. A home
with no line, a line with no county, or a county that we can't place is a
question that names how many homes. It is never guessed. A name that is close
to a named county and is not its name, such as Dade or Manhattan, is asked
about too.

Homes in two areas, or in two states: each exam gets the price of its own
home. The workbook's tab "Prices used" shows every list that was used.

One limit. We hold no list of every county of a state. A county that is
spelled in a way that is like no named county gets the price of the rest of
its state. The tab "Prices used" shows each area and how many homes it has.

## What is missing

- New York's trip fee for 2027. A New York month of 2027 ends as our side:
  "we have no trip fee for New York in January 2027".
- All other states and years. They end as our side too: "we have no prices
  for" that state and month.

## The sample month

`sample-review-fees-florida-2026.csv` holds the prices of the made-up sample
month. It has the same prices as `medicare-florida-99.csv` for 2026, from
18 May 2026 on. A test compares the two. It is not in the register, so no
price is in the register twice.

`sample-clients.csv` holds the settings of the made-up sample company, client
003. `sample-homes.csv` holds its eight made-up homes, all in the rest of
Florida.

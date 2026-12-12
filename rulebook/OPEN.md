# Open: rules left out, and why

A rule is written only from a primary source read in the session that writes it. These were not, so they are not rules yet.

| Rule | What it would check | Why it is left out |
|---|---|---|
| PXR-008 | The claim's payer matches the patient's coverage on the date of service: Medicare fee-for-service, Medicare Advantage or Medicaid, dual eligibles included. | No primary source was read for it on 12 December 2026. The data checks DQ-006 and DQ-007 cover the mechanics on synthetic data. The Medicare Advantage and Medicaid rules behind it (42 CFR part 422; 42 CFR 435.915) are still to be read. |
| PXR-009 | The views billed match the images taken. | The two sources the prototype's check names (the CMS NCCI Policy Manual, chapter 9, and a CMS public use file for the view counts) were not read again in this session. The data check DQ-011 runs the mechanics. |
| PXR-011 | The paid amount on a Medicare fee-for-service line equals the public rate for the code, modifier, locality and date. | It needs the fee schedule files, each contractor's transport rates and the sequestration guidance. None was read. Transport (R0070, R0075) has no national rate: each Medicare contractor sets it (Claims Processing Manual, chapter 13, 90.3). |
| PXR-004, in part | The radiology code billed with transport is on the Medicare contractor's payable list. | No contractor's list was read. PXR-004 as written checks only that a radiology code is billed with R0075. |
| PXR-007, in part | The ordering practitioner is the one treating the patient (42 CFR 410.32(a)). | The source was read and is cited. The synthetic flow has no field that says who is treating the patient, so no check reads it. |
| PAY-003, in part | The same policy under the Truli for Health name. | The link for that copy returned "not found". PAY-003 is written from the Florida Blue copy of policy 10-029 and claims no more than that. |

## Draft rules from the consulting-firm proposals

None is adopted yet. Each names primary sources that are still to be read.

| Proposal | Subject | Status |
|---|---|---|
| 1 | Paid amount against the public Medicare rate (PXR-011) | open; see above |
| 2 | Stay status: Medicare Advantage mid-stay cut-offs and Medicaid retroactive windows | open; sources not read |
| 3 | Dispatch log matched to transport lines and accessions | open; sources not read |
| 4 | Denial reasons and appeal windows | open; sources not read |
| 5 | Prior-authorization decision times | open; sources not read |
| 6 | Continuity and vendor dependency | open; sources not read |
| 7 | A biller's reported figures recomputed | open; its definitions are not public to fetch |
| 8 | Stop density by facility | open; a derived figure, not a rule |
| 9 | Hits per rule per month | open; a process, not a rule |

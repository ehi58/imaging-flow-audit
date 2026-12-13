# Open: rules left out, and why

A rule is written only from a primary source read in the session that writes it. These were not, so they are not rules yet.

| Rule | What it would check | Why it is left out |
|---|---|---|
| PXR-008 | The claim's payer matches the patient's coverage on the date of service: Medicare fee-for-service, Medicare Advantage or Medicaid, dual eligibles included. | No primary source was read for it on 12 December 2026. The data checks DQ-006 and DQ-007 cover the mechanics on synthetic data. The Medicare Advantage and Medicaid rules behind it (42 CFR part 422; 42 CFR 435.915) are still to be read. |
| PXR-011 | The paid amount on a Medicare fee-for-service line equals the public rate for the code, modifier, locality and date. | It needs the fee schedule files, each contractor's transport rates and the sequestration guidance. None was read. Transport (R0070, R0075) has no national rate: each Medicare contractor sets it (Claims Processing Manual, chapter 13, 90.3). |
| PXR-004, in part | The payable lists of the Medicare contractors for Jurisdiction L (NJ, PA, DE, MD, DC), Jurisdiction K (NY and New England) and Jurisdiction N (FL). | **No such list was found for any of the three**, on 13 December 2026. Each publishes a page of transport rates for R0070 and R0075, and none of those pages names a radiology code. Jurisdiction K's page (https://provider.wellpointfederal.com/portable-x-ray-cost-analysis-survey) and Jurisdiction N's page (https://medicare.fcso.com/fee-schedules/part-b-reimbursement-fees-transportation-portable-x-ray-equipment-r0070r0075) were fetched and searched: R0070 was found on both, and no five-digit radiology code on either. Jurisdiction L's page (https://www.novitas-solutions.com/webcenter/portal/MedicareJL/pagebyid?contentId=00005778) loads its text with scripts, so it was read through a web reader only, not as a file. A web search of the three sites and of the Medicare Coverage Database found no billing article on portable x-ray suppliers from these contractors. The database's own search sits behind a licence click-through and was not run. A search that finds nothing is not proof that nothing exists: a person should check each contractor's site, or ask the contractor. Until a list is read, the list part of PXR-004 applies to Jurisdiction E only (`rulebook/lists/pxr-payable-codes-JE.yaml`). **National sources, read 13 December 2026:** the Claims Processing Manual, chapter 13, 90.3.4 says R0075 is billed together with the radiology codes, so that part of PXR-004 now applies everywhere. The Benefit Policy Manual, chapter 15, 80.4.3 and 80.4.4 give the scope of the benefit by kind of film and name no procedure code, so they do not support a national code list. |
| PXR-007, in part | The ordering practitioner is the one treating the patient (42 CFR 410.32(a)). | The source was read and is cited. The synthetic flow has no field that says who is treating the patient, so no check reads it. |
| PAY-003, in part | The same policy under the Truli for Health name. | The link for that copy returned "not found", and on 13 December 2026 Ehi confirmed there is no working link for it. PAY-003 stays a Florida Blue rule only, written from Florida Blue's policy 10-029 as revised 9 July 2026. |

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

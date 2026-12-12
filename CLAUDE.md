# imaging-flow-audit: rules for a working session

Read this first. Then read `README.md` (Controls) and `docs/error-catalog.md`.

## Ground rules

1. **Synthetic data only.** No patient data. No client data. No company names.
2. **The repo is public.** Work on a branch. Open a draft PR. Do not merge.
3. **Run the publish scan before every push:** `pytest -q tests/test_publish_scan.py`.
4. **Never tune a rule to its hold-out.** Hold-outs stay scored apart. A miss stays in the table.
5. **Each change to a rule gets its own commit and a line in `docs/error-catalog.md`.**
6. **A new rule is written from its catalog text first.** Then the injector. Then one hold-out, after the rule is frozen.
7. **Do not reuse E10.** New rules take the next free number. E13 to E15 are taken.
8. **Use simple sentences in all plain-language text.** That means reports, the catalog and the corrections table.
9. **Paraphrase CPT descriptors.** The AMA holds the copyright.
10. **A view count, a field position or a regulation is confirmed from a primary source** and the source is named: the CMS file or a MAC article, the HL7 standard, DICOM PS3.3, the eCFR.

## The corrections rule

- **Auto.** The pipeline applies the fix by itself only when it is a safe data-mapping fix, and it logs the change. Today that is E03 only.
- **Draft.** The pipeline drafts the fix. A person approves it.
- **Person.** A person has to decide. The pipeline says what to check.
- **Held.** A draft may not write a value that another open flag questions: a member ID under E05, coverage under E06, an NPI under E08, an accession under E01. The draft waits. Its row names the flag to clear first.

The pipeline never changes a claim by itself. Fixes go to copies of a run, never to the generated files.

## Controls to keep

- The clean run flags nothing. On the injected run every rule fires.
- Unexplained flags stay at zero.
- A negative result needs a positive control beside it.
- The corrections stage and the extract never read `truth/`. Only the scorer does (`audit.score`, `audit.score_new_flags`).
- A fix must not create a flag. A new flag counts as uncovered, not created, only when the rule did not check the record before the fix and the scorer finds its planted error. The run reports three numbers: created (target 0), uncovered and held.
- A rule changes only for a sourced, real-world reason. It never changes to keep the counts tidy. Explain an expected flag in the truth table (a cascade row) instead.
- The v2.5.1 extract gives the same flags as the v2.8 extract.

## Running it

- Python 3.12 in `.venv`. `run_all.py --months 24` is the run the committed reports come from.
- Timings depend on the machine. A 24-month run of main with `--no-validate` took about 4 minutes on a Linux cloud machine and 36 minutes on a Windows PC. Reading the DICOM headers back is the slow part on Windows. Plan on the PC numbers.
- With HL7 validation on, the 24-month run takes much longer and a lot of memory. Run one heavy job at a time.
- `scripts/trial_run_24m.ps1` runs the tests, the 24-month run with the corrections stage, and the parity check, one after another, with a log each in `logs/`. On the Windows PC it took 74 minutes.
- `python scripts/parity_check.py` reads a finished run through the v2.5.1 messages and writes `reports/parity.md`.
- After a 24-month run: `python scripts/write_readme_recall.py` refreshes the README tables.
- If `src/flow/hl7_messages.py` changes: `python scripts/write_field_notes.py`.

## Open

- No step models a practitioner reading and acknowledging a result.
- No rule reads the Part A stay window yet.

## Lab and monitor

- `lab/` is a pretend client in Docker. `monitor/` watches it. Both use synthetic data only.
- Read `docs/lab/rules.md` before you touch either. It holds the shared rules, the time rules and the double-check rules.
- Every lab port binds to 127.0.0.1. Lab passwords live in `lab/.env` and keys in `lab/certs/`. Both are gitignored.
- Never run the lab while a 24-month run is going. Stop the lab when a step ends.
- The lab's engine is Open Integration Engine 4.7.0. Engine 4.5.2 and Mirth Connect 3.12.0 are version-test targets only. Start them only through `lab\test-versions.ps1` or `lab\upgrade-rehearsal.ps1`.
- The copy to the monitor must never slow the client's traffic. Keep every `copy-to-monitor` destination on "queue always". Test C6 fails if this breaks.
- The monitor holds no engine login. The engine pushes its own counts. Never add one.
- Never call the engine's "remove all messages". The data pruner cleans up.
- Never trust the engine's answer to a channel import. Mirth Connect 3.12.0 answered 200 and stored empty channels. `lab/engine/configure.py` reads every channel back and checks it is deployed and started. Keep that check.
- A time with no offset is read in a time zone by name, such as America/New_York. Never add a fixed offset setting.
- A rejected message has two lab modes: "move-on" (the default, and what the engine does by itself) and "block" (`lab\up.ps1 -OnReject block`). Tests must leave the lab in "move-on".
- Images reach Orthanc from `lab/driver/xray_unit.py` only: worklist query, then C-STORE.
- How to run the lab: `docs/lab/runbook.md`. HL7 field positions for each version: `docs/lab/hl7-versions.md`.

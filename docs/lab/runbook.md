# Lab runbook

Synthetic lab. Not a client system. Every message, image and name in it is made up.

Read `docs/lab/rules.md` first.

## Before a run

1. Close Chrome and Brave.
2. Make sure no 24-month pipeline run is going. Never run the lab beside one.
3. Start Docker Desktop.
4. `lab\up.ps1` checks free memory and stops if less than 8 GB is free.

## Commands

| Command | What it does |
|---|---|
| `lab\setup.ps1` | First time only. Writes generated passwords to `lab\.env`, makes the lab certificates, and builds the lab's two images. `-Force` makes new passwords and certificates; follow it with `lab\down.ps1 -Wipe`. |
| `lab\up.ps1` | Starts the lab on Open Integration Engine 4.7.0 and loads the channels. |
| `lab\down.ps1` | Stops the lab. `-Wipe` also deletes its data volumes. |
| `lab\run.ps1 -Speed 60 -Seed 1` | Plays one synthetic day. |
| `lab\test.ps1` | Runs every connection test on seeds 1 and 2. About 75 minutes. |
| `lab\test-versions.ps1` | The engine version test. Starts each of the three engines in turn. The lab must be down first. |
| `lab\upgrade-rehearsal.ps1` | Exports the channels from engine 4.5.2, imports them into 4.7.0 and runs C1. The lab must be down first. |

Stop the lab when a step ends.

## Ports

Every port binds to 127.0.0.1. Nothing listens on the home network.

| Port | What |
|---|---|
| 6661, 6662 | The engine's MLLP listeners: orders, results |
| 6671 | The monitor listener (MLLP over mutual TLS) |
| 8443 | The engine's admin API. The tests use it. The monitor does not. |
| 8042, 4242 | Orthanc: REST, DICOM |
| 8090 | HAPI FHIR |
| 8088 | The read-only gateway (HTTPS) |
| 15432 | Postgres |

**Postgres is on 15432, not 5432.** A local Postgres on the PC often holds 5432 already. Inside the lab's network the containers still use 5432.

## The older engines

Open Integration Engine 4.5.2 and Mirth Connect 3.12.0 have known security flaws. They are in the lab so the monitor can be tested against what a client may still run.

- Start them only through `lab\test-versions.ps1` or `lab\upgrade-rehearsal.ps1`.
- They listen on 127.0.0.1 only.
- They get synthetic data only.
- Each has its own database, so no engine reads another's tables.

## The x-ray unit

`lab/driver/xray_unit.py` plays the x-ray unit. For each exam it asks Orthanc for the worklist entry (DICOM C-FIND), then sends the images (DICOM C-STORE). Images reach Orthanc this way and no other. Orthanc takes DICOM only from the registered unit, `LABXR1`.

The worklist entries come from the lab RIS. When an order arrives, the RIS writes a worklist file that Orthanc's worklist plugin serves.

The script runs on the host and needs `lab/requirements-host.txt`.

## Clients

The monitor knows its clients from `monitor/config/clients.yaml`: an ID, the common name of the client's certificate, the UTC offset to assume when a time has none, and what a missing priority counts as.

The lab has two clients, `CL-A` and `CL-B`. Each has its own certificate and its own read-only database role. Row-level security in Postgres keeps their rows apart.

## Where results go

- `lab\logs\connection-results.jsonl`: one line of numbers per test.
- `lab\logs\memory-*.tsv`: memory samples per test.
- `lab\logs\` is not committed.

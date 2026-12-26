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
| `lab\up.ps1` | Starts the lab on Open Integration Engine 4.7.0 and loads the channels. It reads each channel back after the import and checks that it is deployed and started. `-OnReject block` picks the other lab mode for a rejected message (see below). |
| `lab\down.ps1` | Stops the lab. `-Wipe` also deletes its data volumes. |
| `lab\run.ps1 -Speed 60 -Seed 1` | Plays one synthetic day. |
| `lab\test.ps1` | Runs every connection test on seeds 1 and 2. About 60 minutes. Run it on freshly wiped volumes (`lab\down.ps1 -Wipe`, then `lab\up.ps1`): the volume test fails if the engine still stores errored messages from an earlier run, because the pruner keeps those. |
| `lab\test-versions.ps1` | The engine version test. Starts each of the three engines in turn. The lab must be down first. |
| `lab\upgrade-rehearsal.ps1` | Exports the channels from engine 4.5.2, imports them into 4.7.0 and runs C1. The lab must be down first. |
| `lab\soak.ps1` | The soak test: synthetic days at lab speed 60 for 12 real hours (`-Hours` changes it). Start it on freshly wiped volumes: `lab\down.ps1 -Wipe`, then `lab\up.ps1 -JcmdAccess`. The engine's rule forces a full collection at the 1-hour baseline and at the end, with jcmd from the JDK image in `lab\IMAGES.md` (pull it first). Run nothing else heavy beside it. The memory rule is in `docs/lab/engine.md`. |
| `lab\soak-run.ps1` | The whole soak in one step: wipes the volumes, starts the lab with jcmd access, runs `lab\soak.ps1`, then stops the lab and keeps its data. Before the stop it saves every container's log to `lab\logs\soak-containers` (`lab\save-logs.ps1`) and asks the tracking guard again. Its notes are in `lab\logs\soak-run.txt`. |
| `python lab\driver\memrule_control.py` | The memory rule's control, on two small containers that are not the lab. About 6 minutes. Run it before a soak. |
| `lab\engine-diagnosis.ps1` | Where does the engine's process memory grow? The soak's load for 12 hours (or `-Hours N`; `-HeapPreTouch` is the cause test of 15 December) on engine 4.7.0 with Java native memory tracking on, a snapshot every 30 minutes. No pass or fail. It wipes the lab's volumes and leaves the lab stopped with its data. `-Check` only checks that tracking can be read on a lab that is up. The JDK image in `lab\IMAGES.md` must be pulled first. |
| `lab\engine-growth.ps1` | Does the engine's memory grow because of our parts? Three 30-minute arms on engine 4.7.0: with our copies and stats channel, without them, and with them again. About 1 hour 50 minutes. It wipes the lab's volumes and leaves the lab stopped. |

Stop the lab when a step ends.

The alert programs and the stand-in mailbox run on the PC, not in Docker. Their commands are in `docs/lab/bad-data.md`. When the lab is up, the listener writes its alerts into `lab\outbox`, which is not committed.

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

## A rejected message: two lab modes

A destination can reject a message with AE or AR. Real sites handle that in one of two ways, and the lab has both.

| Mode | What the engine does | What follows |
|---|---|---|
| `move-on` ("error and move on", the default) | It ends the rejected message as an error and sends the next one. | The rest flow normally. The rejected message is never delivered. |
| `block` | It sends the rejected message again every second, in order, with no limit. | Every message behind it waits for as long as the rejection lasts. |

- `lab\up.ps1` starts in `move-on`. That is what the engine does with the saved channels as they are (measured 12 December 2026). `lab\up.ps1 -OnReject block` starts in `block`.
- A link that is down, or no reply at all, is not a rejection. Those messages are queued and sent again in both modes.
- `block` is a small edit to the reply step of `to-ris` and `to-facility-inbox`, made when the channels are loaded. The saved exports stay as they are.
- To make the facility inbox reject a result, write `lab\run\inbox-reject.json`: `{"control_ids": ["RPT0010003"], "code": "AE"}`. Delete the file to stop. The inbox reads it for every message.
- Test C11 runs both modes and leaves the lab in `move-on`.

## The x-ray unit

`lab/driver/xray_unit.py` plays the x-ray unit. For each exam it asks Orthanc for the worklist entry (DICOM C-FIND), then sends the images (DICOM C-STORE). Images reach Orthanc this way and no other. Orthanc takes DICOM only from the registered unit, `LABXR1`.

The worklist entries come from the lab RIS. When an order arrives, the RIS writes a worklist file that Orthanc's worklist plugin serves.

The script runs on the host and needs `lab/requirements-host.txt`.

## Clients

The monitor knows its clients from `monitor/config/clients.yaml`: an ID, the common name of the client's certificate, the time zone name to use when a time has no offset (such as `America/New_York`; a fixed offset is refused), and what a missing priority counts as.

The lab has two clients, `CL-A` and `CL-B`. Each has its own certificate and its own read-only database role. Row-level security in Postgres keeps their rows apart.

## Where results go

- `lab\logs\connection-results.jsonl`: one line of numbers per test.
- `lab\logs\memory-*.tsv`: memory samples per test.
- `lab\logs\soak-result.json`, `soak-cycles.jsonl`, `soak-prunes.jsonl`, `soak-memory-split.tsv`, `soak-connections.tsv`, `soak-memory.tsv`, `soak-gc-oie.tsv`, `soak-gc-hapi.tsv`, `soak-engine-regions.tsv` (the engine's memory by labelled region, every 30 seconds) and `soak-engine\` (the baseline and end readings): the soak test.
- `lab\logs\memrule-control.json`: the memory rule's control.
- `lab\logs\engine-growth-result.json` and `engine-growth-<arm>.json`: the engine growth test.
- `lab\logs\bad-messages-results.jsonl`: the bad-message test (`lab\tests\test_bad_messages.py`).
- `lab\logs\` is not committed.

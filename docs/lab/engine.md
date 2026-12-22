# The lab's interface engine

Synthetic lab. Not a client system.

The lab's engine is Open Integration Engine 4.7.0, the open-source fork of Mirth Connect. The project publishes no 4.7.0 container image, so the lab builds one from the project's own v4.7.0 release file. The build is pinned to the release tag and to the file's checksum (`lab/engine/oie-4.7.0/Dockerfile`, `lab/IMAGES.md`).

Two older engines are kept as version-test targets only: Open Integration Engine 4.5.2 and Mirth Connect 3.12.0. Both have known security flaws that later releases fixed. Run them only through `lab\test-versions.ps1` or `lab\upgrade-rehearsal.ps1`, only on 127.0.0.1, and only with synthetic data.

`lab/engine/configure.py` sets the engine up through its REST API. Nothing is clicked by hand. The script:

1. waits for the API on `127.0.0.1:8443`;
2. makes sure the admin login is the generated password from `lab/.env`, and checks that the old default login does not work;
3. loads the four saved channel exports from `lab/engine/channels/` and deploys them;
4. turns the data pruner on.

The exports hold container names and ports. They hold no password, key or token. They were exported from Mirth Connect 3.12.0, the oldest engine the lab tests, so that all three engines can load the same files (see "Three engine versions" below).

## Channels

| Channel | Source | Destination 1 | Destination 2 |
|---|---|---|---|
| Orders | MLLP listener, port 6661 | `to-ris`: the lab RIS, `ris:6700` | `copy-to-monitor` |
| Results | MLLP listener, port 6662 | `to-facility-inbox`: `facility-inbox:6701` | `copy-to-monitor` |
| Outcomes | another channel only (a Channel Reader) | `copy-to-monitor` | |
| Stats | a script that runs every real minute | `copy-to-monitor` | |

- Each destination runs in its own chain. A slow RIS does not hold back the monitor's copy.
- Every destination has a queue. When the link is closed or no reply comes, the send is tried again every second, in order, with no limit.
- A reply of AE or AR is different. The engine ends that message as an error after one try and goes on. This page used to say a rejection was retried like a closed link. No test had rejected a message then. Test C11 did on 12 December 2026, and the page was wrong. See "A message the destination rejects" below.
- Messages are stored in the engine's own database, because a queue needs them.

## The copy to the monitor never slows the client's traffic

Two settings make this true.

1. **Every `copy-to-monitor` destination is set to "queue always".** The source thread never tries the copy itself. It puts the copy in the queue and goes on. A separate queue thread sends it.
2. **The Outcomes channel has its source queue on.** Handing a destination's reply to Outcomes only stores it. It never waits for Outcomes to reach the monitor.

The real destinations, `to-ris` and `to-facility-inbox`, still try first. That is the client's own traffic, and the lab leaves it as a client would have it.

### What the first design got wrong

In the first lab design every destination tried first and queued only on failure. With the monitor listener stopped, some of the engine's acknowledgments to the sender took about 2 seconds.

The cause, measured with `lab/engine/measure_ack_delay.py`:

- The source thread waits for the first try of every destination before it replies to the sender.
- The first try of the monitor copy goes to the TLS sidecar. The sidecar accepts the link and then waits 2 seconds for the monitor listener before it gives up (`proxy_connect_timeout 2s`).
- So the first message on each channel after the monitor goes down waits those 2 seconds. Later messages join the queue behind it and do not wait, until the queue empties and the next message tries first again.

The measurement sends 30 messages with the monitor up and 30 with it down, for each of four designs. The numbers are the engine's acknowledgment to the sender, in milliseconds, on synthetic traffic, from one run on 11 December 2026.

| Copy tries first | Outcomes waits | Monitor up: median, 95th percentile | Monitor down: median, 95th percentile |
|---|---|---|---|
| yes | yes (the first design) | 94, 125 | 47, 2,031 |
| no | yes | 62, 109 | 63, 125 |
| yes | no | 78, 94 | 62, 2,015 |
| no | no (the design now) | 62, 94 | 62, 79 |

The delay follows "copy tries first" and nothing else. Connection test C6 holds the fix in place: it fails if the median or the 95th percentile moves by more than 100 ms when the monitor is down.

## How the monitor sees each delivery outcome

The monitor must see whether the RIS or the facility inbox took each message, and when. The lab uses the destination's own acknowledgment.

1. `to-ris` and `to-facility-inbox` each have a response step. When a reply comes back, the step hands the reply, as it is, to the Outcomes channel.
2. Outcomes sends it to the monitor over the same encrypted link as the copies.
3. The monitor stores it like any message. It keeps the code (MSA-1: AA, AE or AR), the control ID it answers (MSA-2), and three times.

So for one order the monitor holds two rows: the copy, and the RIS's reply.

**A timeout has no reply to forward.** The monitor knows a timeout by what is missing: it holds the copy and no reply for it.

## A message the destination rejects: two lab modes

A destination can answer AE or AR. Real sites handle that in one of two ways. The lab has both, and test C11 runs both.

| Mode | What the engine does | What follows |
|---|---|---|
| `move-on` ("error and move on") | It ends the rejected message as an error after one try and sends the next. | The rest flow normally. The rejected message is never delivered. |
| `block` | It keeps the rejected message at the head of the queue and sends it again every second, with no limit. | Every message behind it waits for as long as the rejection lasts. |

- **`move-on` is what the engine does by itself** with the lab's channels as saved. Measured on 12 December 2026 on engine 4.7.0: one AE, one try, the message counted as an error, and the next message delivered within a second. So `move-on` is the lab's default.
- **`block` is a small edit** to the reply step of `to-ris` and `to-facility-inbox`. When the reply holds `MSA|AE` or `MSA|AR`, the step sets the message's status back to queued. `lab\up.ps1 -OnReject block` loads it. The saved exports do not change.
- A link that is down, or no reply at all, is not a rejection. Those messages are queued and sent again in both modes (tests C2 and C3).
- In both modes the monitor gets every reply, so it sees each AE. In `block` it sees the same AE about once a second.
- In both modes the copy to the monitor does not wait for the destination. C11 checks that.

## The engine's own counts, with no login

The monitor never holds an engine login. The open-source engine has no read-only user: every user is an administrator.

Instead, the Stats channel runs inside the engine. Every real minute it reads the engine's own counts for every channel and connector: received, filtered, queued, sent, errored, and the connector's state. It writes them into one message, one `ZST` segment per connector, and sends it to the monitor over the same encrypted link. The monitor stores one row per connector in `engine_stats`.

The stats message uses real time, not the lab clock, because it is a heartbeat.

The connection tests do use the engine's admin login. They compare the pushed counts with the engine's API, connector by connector.

## The encrypted link

The open-source engine's TCP sender has no TLS. So the engine sends plain MLLP to `127.0.0.1:6670`, where a small nginx container (`tls-sidecar`) listens. The sidecar shares the engine's network namespace, so the plain-text hop never leaves the engine's own loopback. The sidecar opens a TLS link to the monitor listener:

- TLS 1.2 or newer;
- the sidecar checks the listener's certificate against the lab CA and the name `monitor-listener`;
- the sidecar shows the client's certificate. The listener refuses a client with no certificate, and it takes the client's identity from the certificate, not from the message.

### After an engine crash

When the engine's container restarts it gets a new network namespace, and a sidecar left in the old one is cut off. The lab handles this with no manual step:

- The engine container restarts itself when its process dies (`restart: on-failure`, with an init process so the Java process is not process 1).
- The sidecar watches its own network link. When the engine's namespace goes away, the link disappears, and the sidecar exits. Docker starts it again (`restart: always`), and it joins the engine's new namespace.
- A health check reports the sidecar healthy only when the link is there and nginx is listening.

The test kills the engine's Java process inside the container. It does not stop the lab. It then sends more messages and checks that all of them reach the monitor, with nothing restarted by hand.

## Clean-up of stored messages

The lab never calls the engine's "remove all messages". In the first lab work that call hung the engine's API once.

Instead the engine's data pruner is on. Every channel keeps its messages for 1 day, the shortest period the engine takes. The pruner runs every hour. The volume test (C8) starts the pruner in the middle of heavy traffic and checks that it removes old messages and that no acknowledgment stalls.

## Three engine versions

The version test (C9, `lab\test-versions.ps1`) runs C1, C2, C3, C5 and C6 on each engine, one at a time, on two seeds.

| | Mirth Connect 3.12.0 | Open Integration Engine 4.5.2 | Open Integration Engine 4.7.0 |
|---|---|---|---|
| Role in the lab | version test only | version test only | the lab's engine |
| Image | NextGen's own, from 2021 | the project's own | built here from the project's release file |
| Java | 11 | 17 | 17 |
| Default admin login at first start | works, until `configure.py` changes it | works, until `configure.py` changes it | does not exist; the lab sets a generated password at first start |
| Loads the shared channel exports | yes | yes | yes |
| REST API calls the lab uses | the same | the same | the same |
| TLS sidecar | the same | the same | the same |
| Data pruner API | the same | the same | the same |

What differed:

- **Channel import goes one way only.** An engine reads exports from its own version and from older ones. It does not read a newer engine's export. Mirth Connect 3.12.0 answered HTTP 200 to exports saved by engine 4.7.0, then stored each one as an empty channel described as "This channel is invalid", and deployed nothing. The API call did not report an error. Engine 4.5.2 did load the 4.7.0 exports. So the lab commits one set of exports, saved by Mirth Connect 3.12.0, and every engine loads that set. A unit test fails if a committed export carries a newer version label.
- **The default login.** The two older engines start with a well-known admin login. Engine 4.7.0 does not.
- **After every import the lab reads each channel back.** An HTTP 200 is not taken as success. `configure.py` exports each channel from the engine, compares it with what it sent (id, name, source connector, and each destination's name, type and enabled flag), then deploys and waits until every channel and every enabled destination reports STARTED. If any step fails it stops and names the channel.
- **Nothing else.** The API calls, the channel settings, the sidecar and the pruner calls worked unchanged on all three. The acknowledgment timings were alike.

### Upgrade rehearsal

`lab\upgrade-rehearsal.ps1` exports the four channels from engine 4.5.2, imports them into engine 4.7.0 and runs C1 on the imported channels.

Result on 12 December 2026: 4 of 4 channels were stored as sent, deployed and started, and C1 passed on both seeds. Nothing broke. `docs/lab/engine-versions.md` lists what differed and what the lab could not exercise.

## Times with no offset

A sender that writes times with no UTC offset is read in the facility's zone, by name: `America/New_York`, not `-0500`. A fixed offset is wrong for half the year. `monitor/config/clients.yaml` holds one zone per client, and may hold one per facility. The clients file refuses a fixed offset or an abbreviation such as `EST`.

- Each stored row says whether its offset was assumed, and from which zone.
- At a clock change the monitor adds a note: a local time that happens twice is read as the first one, and a local time that never happens is flagged.
- One lab feed still sends no offsets. Its test sends a January message and a July message and checks `-0500` and `-0400`.

## The soak test, 12 December 2026

`lab\soak.ps1` played synthetic days at lab speed 60 for 4 real hours on engine 4.7.0. The pass rule was fixed before the run and was not changed after it.

**Result: did not pass.** One of the rule's four parts failed.

| Part of the rule | Result | Numbers |
|---|---|---|
| Nothing lost or doubled | pass | 32 cycles. 1,920 of 1,920 source messages acknowledged. 3,840 of 3,840 rows at the monitor. 0 lost, 0 doubled. |
| Peak memory within the 6 GB budget | pass | Peak 1,571 MiB of 6,144 MiB. |
| Listener memory flat | pass | 28.6 MiB to 28.8 MiB. Fitted rise 0.02 MiB per hour. |
| Whole-lab memory flat | **fail** | After a 1-hour warm-up, the fitted rise over 3.07 hours was 87.1 MiB (28.4 MiB per hour). The limit was 5% of the average, 76.5 MiB. First sample of the run 1,482.7 MiB; last 1,571.2 MiB. |

Other numbers: 0.13 source messages per second and 0.26 monitor rows per second (the normal day at speed 60). Monitor database growth: 967 KiB per 1,000 rows. Engine message store: 14,958 KiB per 1,000 source messages; the engine's database grew 36.8 MiB. The engine pushed its stats 245 times, 60 seconds apart every time.

Where the rise was, by container (figures are what Docker reports, which leaves out file cache that is not in active use):

| Container | First sample | Last sample | Fitted rise per hour after warm-up | What grew |
|---|---|---|---|---|
| Postgres | 64.5 MiB | 92.4 MiB | 9.9 MiB | Its shared buffers and file cache. Not process memory. See below. |
| HAPI FHIR | 989.5 MiB | 991.8 MiB | 7.6 MiB | Process memory (the Java process). It fell to about 960 MiB early in the run and climbed back. |
| The engine | 303.2 MiB | 330.0 MiB | 6.0 MiB | Process memory (the Java process). |
| Orthanc | 24.4 MiB | 45.6 MiB | 4.8 MiB | Mostly process memory. |
| Listener, RIS, inbox, gateway, sidecar | | | 0.0 each | Flat. |

Process memory against file cache, for Postgres and HAPI:

| | When | Process memory | Shared memory | File cache |
|---|---|---|---|---|
| Postgres | 09:41, 3.0 hours in | 16.1 MiB | 53.5 MiB | 69.4 MiB |
| Postgres | 10:45, the end | 13.7 MiB | 63.6 MiB | 79.7 MiB |
| HAPI FHIR | 09:41, 3.0 hours in | 979.8 MiB | 0 | 20.8 MiB |
| HAPI FHIR | 10:45, the end | 984.4 MiB | 0 | 20.8 MiB |

- **This split was not recorded from the start of the soak.** The soak's own sampler records one figure per container. The split was added 3.0 hours in, and sampled every 2 minutes for the last 64 minutes (`lab\logs\soak-memory-split.tsv`, 33 samples). A full start-to-end split needs another soak.
- **Postgres: only cache and shared buffers grew, as far as it was measured.** In the last 64 minutes its process memory fell by 2.4 MiB, its shared buffers grew 10.1 MiB and its file cache grew 10.3 MiB. Its process memory at the end was 13.7 MiB, so process memory cannot account for the 27.9 MiB the container gained over the run. Shared buffers are capped at 128 MB in the lab.
- **HAPI: process memory grew.** 4.5 MiB in the last 64 minutes (4.2 MiB per hour), and 7.6 MiB per hour fitted over the last 3.07 hours. Its file cache did not move. The run does not show whether this is a leak or a Java heap still filling toward its ceiling.
- The engine's 6.0 MiB per hour and Orthanc's 4.8 MiB per hour are process memory too. They were measured at the end only (engine 326.7 MiB of process memory, Orthanc 39.1 MiB).

### Memory split for each container

Only four containers were split, and only Postgres and HAPI more than once. Nothing was split before 3.0 hours in. "Docker's figure" is what the pass rule reads.

| Container | Docker's figure, first to last sample of the run | Process memory | Shared memory | File cache | Kernel | When the split was read |
|---|---|---|---|---|---|---|
| Postgres | 64.5 to 92.4 MiB | 16.1 to 13.7 MiB | 53.5 to 63.6 MiB | 69.4 to 79.7 MiB | 10.7 to 10.8 MiB | 09:41 to 10:45 |
| HAPI FHIR | 989.5 to 991.8 MiB | 979.8 to 984.4 MiB | 0 | 20.8 to 20.8 MiB | not read | 09:41 to 10:45, from the Java process, not the container |
| The engine | 303.2 to 330.0 MiB | 326.7 MiB | 0 | 2.6 MiB | 4.7 MiB | 10:46 only |
| Orthanc | 24.4 to 45.6 MiB | 39.1 MiB | 0 | 21.1 MiB | 4.7 MiB | 10:46 only |
| Listener | 28.5 to 28.8 MiB | not split | | | | |
| RIS | 25.2 to 34.4 MiB (34.6 at the end of warm-up) | not split | | | | |
| Facility inbox | 19.9 to 20.5 MiB | not split | | | | |
| Gateway | 24.4 to 24.3 MiB | not split | | | | |
| TLS sidecar | 3.0 to 3.4 MiB | not split | | | | |

- The five containers not split were flat by Docker's figure after warm-up, so they added nothing to the rise.
- For the engine and Orthanc there is one reading, so the run does not show which part grew. At the end, nearly all of the engine's memory was process memory. Orthanc held 39.1 MiB of process memory and 21.1 MiB of file cache.

### Postgres connections

**The number of open connections at the start and at the end of the soak was not recorded.** The lab is stopped, so it cannot be read now. What Postgres kept on its volume is a running total per database since the volumes were wiped just before the soak:

| Database | Sessions opened | Ended abnormally | Total time connected | Used by |
|---|---|---|---|---|
| monitor | 9,102 | 0 | 147 s | the listener, and the soak's own checks |
| ris | 1,026 | 0 | 11 s | the lab RIS |
| oie47 | 109 | 4 abandoned | 78,854 s | the engine |

Postgres allows 100 connections. None was refused.

- **The run does not show a leak of connections by our services.** The monitor database's 9,102 sessions lasted 16 ms each on average and every one closed cleanly. A leaked connection stays open; these did not. Postgres process memory, which is where an open connection costs memory, fell from 16.1 to 13.7 MiB in the measured window.
- **It does show churn.** The listener and the lab RIS keep one connection per worker thread, and a new thread starts for each connection the engine opens. So each opens a new database connection for nearly every message: 9,102 sessions for 3,840 rows stored. The share that came from the soak's own checks was not counted apart.
- What grew in Postgres was shared buffers (capped at 128 MB) and file cache, while the engine's database grew 36.8 MiB.

## The 12-hour soak, 13 December 2026

`lab\soak.ps1`, engine 4.7.0, synthetic data, wiped volumes, lab speed 60, the memory rule of 13 December. It ran 12.07 hours: 94 cycles, 5,640 source messages, 11,280 monitor rows.

**Result: failed.** One blocking check failed: the engine's process memory was not flat. One check that does not block failed: Orthanc. Every check on our own parts passed. The rule was not changed.

| Check | Result |
|---|---|
| Ran the full time | pass |
| Nothing lost or doubled | pass: 11,280 of 11,280 rows, 0 lost, 0 doubled, 0 of 94 cycles with a problem |
| Memory sampled, split recorded from the first sample | pass: 1,435 samples, 0 readings missed |
| Our own services flat (listener, RIS, inbox, gateway, sidecar) | pass: 5 of 5 |
| Postgres flat | pass |
| Engine flat | **fail** |
| Stand-ins flat (HAPI, Orthanc) | **fail** (Orthanc). Does not block. |
| Ceilings held | pass: peak whole-lab figure 1,608 MiB against 6,144 |
| Our connections within their pools | pass |
| Engine database stops growing once the pruner runs | pass |

### Process memory for each container

Fitted over the 11.06 hours after the 1-hour warm-up. The limit is 5% of the container's average, or 3 MiB if that is larger.

| Container | End of warm-up to end | Fitted rise | Limit | Per hour | Result |
|---|---|---|---|---|---|
| monitor-listener | 27.5 to 27.7 MiB | 0.0 MiB | 3.0 | 0.00 | pass |
| ris | 33.0 to 33.0 MiB | 0.0 MiB | 3.0 | 0.00 | pass |
| facility-inbox | 19.8 to 19.8 MiB | 0.0 MiB | 3.0 | 0.00 | pass |
| gateway | 20.1 to 20.1 MiB | 0.0 MiB | 3.0 | 0.00 | pass |
| tls-sidecar | 2.2 to 2.2 MiB | 0.0 MiB | 3.0 | 0.00 | pass |
| postgres | 18.3 to 20.8 MiB | 0.5 MiB | 3.0 | 0.05 | pass |
| oie (engine) | 305.8 to 347.4 MiB | 30.9 MiB | 16.4 | 2.79 | **fail** |
| hapi (stand-in) | 940.3 to 1,004.6 MiB | 37.5 MiB | 49.6 | 3.39 | pass |
| orthanc (stand-in) | 24.2 to 38.5 MiB | 10.2 MiB | 3.0 | 0.92 | **fail** |

Postgres shared memory went from 19.4 to 46.4 MiB, under its 160 MiB ceiling. Its file cache went from 113.8 to 62.0 MiB. Cache is reported and not judged.

### The engine's growth (blocking under the rule)

- Process memory rose 30.9 MiB in 11.06 hours, 2.79 MiB an hour, against a limit of 16.4 MiB.
- It did not rise evenly. Hours 1 to 4: about 6.5 MiB an hour. Hours 4 to 8: about 0.5. Hours 8 to 12: about 4.8. A run that rises again after four level hours cannot be called settled.
- The Java heap's live data was level. The two full collections after start-up left 58 MiB at hour 4.0 and 59 MiB at hour 11.9. So the growth is not live objects piling up in the heap. Where it is (heap the Java machine has claimed and not given back, or memory outside the heap) was not measured.
- The engine growth test above found that our parts do not cause the engine's short-run rise. That test ran 30 minutes an arm. It does not show what our parts do over 12 hours.
- The engine's database did stop growing: 20.8 MiB before the second pruning, at most 21.0 MiB before any later one, limit 22.9. Twelve prunings. Two of them left 2 rows, which were messages stored while the pruner ran; no aged row was left by any of them.

Open issue: **the engine's process memory grows about 2.8 MiB an hour in this lab, cause not found.** At that rate the engine would take roughly 240 hours to go from 347 MiB to its 1,024 MiB limit, if the rate held; nothing here shows whether it holds.

### The stand-ins (do not block)

- **Orthanc**, with its storage cache set to 16 MB: rose 10.2 MiB, 0.92 MiB an hour as fitted. Almost all of it came in hours 1 to 4 (24 to 37 MiB); after hour 4 it rose about 0.1 MiB an hour (37 to 39 MiB). It fails the rule as written. Open issue, 0.92 MiB an hour.
- **HAPI**: rose 37.5 MiB, 3.39 MiB an hour, inside its limit of 49.6 MiB, so it passes. Heap after each collection went from 196 to 200 MiB over hours 1 to 12, 0.39 MiB an hour.

### Postgres connections

Counted every 30 seconds, 1,435 times.

| Role | Open at start | Open at end | Most at once | Pool size |
|---|---|---|---|---|
| monitor_rw (the listener) | 2 | 2 | 2 | 2 |
| ris_rw (the RIS) | 0 | 2 | 2 | 2 |
| oie (the engine) | 10 | 4 | 11 | not ours |

The RIS opens its connections on first use, so it had none at the first sample. The leak the 12 December run pointed to (9,102 sessions from the listener) is gone: the listener held two connections for 12 hours.

### What was different on the machine

A browser was opened on the host at 12:15, six and a half hours into the run, and stayed open. The figures above are each container's own memory, read from its control group, so the browser is not in them. Free host memory at the end was 10.9 GB.

## The full connection suite, 13 December 2026

`lab\test.ps1` on wiped volumes, engine 4.7.0, synthetic data, after the soak. **30 of 30 tests passed**: every test on seed 1 and on seed 2, in 55 minutes 53 seconds. This is the first full run with the connection pools, with C8 counting only its own messages, and with the reject mode defaulting to move-on. The log is `lab\logs\test-connections-2026-12-13.log`.

Orthanc's failure in the soak is logged as a slow warm-up in hours 1 to 4 (Ehi's ruling, 13 December). It does not block, and no rule changed.

## Does the engine grow because of our parts? 13 December 2026

`lab\engine-growth.ps1`, engine 4.7.0, synthetic data. Three arms of 30 minutes at lab speed 240, each on wiped volumes and a new engine process, each carrying the same 960 source messages. The first quarter of each arm is warm-up; the figures are fitted over the 23.4 minutes after it. The verdict's rule was fixed before the run.

**Result: our parts do not cause the engine's growth.** It does not block PR #4.

| Arm | Engine process memory, end of warm-up to end | Fitted rise | Java heap after collection, average | Its rise per hour |
|---|---|---|---|---|
| With our copies, reply forwarding and stats channel | 297.3 to 302.1 MiB | 3.0 MiB | 64.0 MiB | 0.0 MiB |
| Without them (Orders and Results only) | 266.9 to 274.2 MiB | 6.4 MiB | 58.0 MiB | 0.0 MiB |
| With them, again | 289.3 to 293.8 MiB | 2.9 MiB | 60.1 MiB | 1.2 MiB |

- The difference is -3.5 MiB: the engine rose more without our parts than with them. The two "with" arms were 0.1 MiB apart, so the noise is small beside the 3 MiB limit.
- The engine's memory rises a few MiB in half an hour with or without us. The Java heap after each collection stayed level in all three arms, so the rise is outside the heap's live data.
- **Our parts do cost memory, as a level.** With them, the engine held about 20 to 30 MiB more process memory than without (289 to 297 MiB against 267 MiB at the end of warm-up), and about 6 MiB more live heap. That is a fixed cost in this test, not growth.
- In the arm without our parts the monitor received nothing: 0 copies, 0 rows, 2 channels. That is the control that the parts were really off.
- The listener's and the RIS's database connections never went over two each, in the arms where they were used.
- Limits: one run of three arms, 30 minutes each, at four times the soak's message rate. It does not say what the engine does over 12 hours; the soak does.

## Engine diagnosis: how it was prepared (run on 14 December, see the next section)

The soak left one open question: where does the engine's process memory grow, if not in the heap's live data? `lab\engine-diagnosis.ps1` is ready to answer it. It has not been run.

**What it does.** It wipes the lab's volumes, starts the lab with `lab\compose.nmt.yaml`, and runs the soak's own load (same cycles, same hourly pruning, lab speed 60) for 12 hours. Every 30 minutes it asks the engine's Java process what memory it has committed, by category, and saves the answer beside the container's process memory. Then it stops the lab and keeps the data.

**What differs from the soak's engine.** Two things, both in `lab\compose.nmt.yaml`: the Java option `-XX:NativeMemoryTracking=summary`, and a small volume on the engine's `/tmp` so that jcmd, in another container, can find the engine's socket file. Tracking costs the engine some speed and about 6 MiB of its own. So this run is not a soak, gives no pass or fail, and is not judged by the memory rule. Its files start with `diagnosis-` and it writes nothing to the results file. The soak and the connection tests refuse to run on an engine started this way.

**What it can tell apart.**

- A category of the Java machine's own memory that grows after the first hour: heap committed, class data, threads, compiled code, the collector, arenas, other allocations.
- Growth the Java machine does not track: the process grows and the tracked total does not. That would point at the C library holding on to freed memory, or at a native library.

It cannot name a line of code. It narrows the place.

**The tool.** jcmd comes from `eclipse-temurin:17.0.21.1_2-jdk-alpine-3.24`, pinned by digest in `lab\IMAGES.md`. It is the JDK build of the engine's own Java release: Java 17.0.21.1+2 on Alpine 3.24.4 in both, read from inside each image. The engine's image has no jcmd, and nothing was added to it.

**Checked on 13 December 2026, in about two minutes on the running lab:**

- The engine started with the option, and its process shows `NativeMemoryTracking=summary`.
- jcmd read the summary: 257 MiB committed in 20 categories, the largest being Java heap 119 MiB, metaspace 54 MiB and compiled code 37 MiB. Tracking's own cost was 6 MiB.
- `baseline` and `summary.diff` work, and so does `GC.heap_info`.
- A first try failed: jcmd in a second container could see the engine's process and could not reach its socket file. The shared `/tmp` volume fixed that with no extra rights for either container.
- Not checked: a full cycle of load under tracking, and the 30-minute snapshot loop over real time. The first minutes of the run will show both.

## Engine diagnosis run, 14 December 2026

This is a diagnostic run, not a soak. It gives no pass or fail. All data is synthetic.

The run was `lab\engine-diagnosis.ps1 -Hours 7` on wiped volumes, engine 4.7.0. It differs from the soak's engine in two ways: Java native memory tracking is on, and the engine's `/tmp` is a small shared volume. That volume is on disk (ext4 on a Docker disk device), not in memory. It held 52 kB in 7 files at every snapshot.

The run lasted 7.04 hours: 55 load cycles, 3,300 source messages, 6,600 monitor rows of 6,600 expected, 0 doubled, 7 prunings, no problems. All 16 snapshots were read. The baseline is snapshot 3, taken at 1.02 hours. The last is at 7.04 hours, 6.02 hours later.

### What grew, baseline to last

| Figure | At 1.02 h | At 7.04 h | Change |
|---|---|---|---|
| Process memory (the soak's figure) | 320.0 MiB | 349.4 MiB | +29.4 MiB |
| Resident memory of the Java process | 337.5 MiB | 368.0 MiB | +30.5 MiB |
| Java's tracked total (committed) | 288.6 MiB | 318.4 MiB | +29.8 MiB |
| Threads | 80 | 80 | 0 |
| In the shared `/tmp` | 52 kB | 52 kB | 0 |

Resident memory by region. Each region is labelled by its address range, from `jcmd GC.heap_info`, `VM.info` and `Compiler.codecache`. The parts add up to +28.5 MiB.

| Area | At 1.02 h | At 7.04 h | Change | How it moved |
|---|---|---|---|---|
| Java heap, old generation | 67.0 | 81.4 | +14.4 | Steady rise to 3.58 h, then level |
| Java heap, young generation | 38.9 | 43.1 | +4.2 | One step at the full collection |
| Code cache | 43.2 | 47.3 | +4.1 | Slowing: +1.0 in the first half hour, about +0.2 per half hour at the end |
| Other anonymous memory (C library, thread stacks, class metadata) | 153.1 | 158.8 | +5.7 | +4.0 of it is one step between 6.02 h and 6.53 h |
| Class space | 8.0 | 8.1 | +0.1 | Level |
| Files (libraries) | 20.1 | 20.2 | +0.1 | Level |

### The five largest regions at the last snapshot

| Region starts at | Resident | Label |
|---|---|---|
| `eaaa0000` | 81.4 MiB | Java heap, old generation |
| `e0000000` | 43.1 MiB | Java heap, young generation |
| `7f53d1326000` | 28.7 MiB | Code cache (profiled code) |
| `7f53d8f0e000` | 17.0 MiB | Code cache (non-profiled code) |
| `7f538d1f0000` | 15.0 MiB | Not labelled. See below |

The fifth region is outside the heap, the class space and the code cache, and at 15 MiB it is not a thread stack. It is C library memory or Java's class metadata outside the class space. The readings taken cannot tell which. It was 15.0 MiB at every snapshot, so it is not part of the growth.

### The largest region is the old generation, and its growth is the heap filling

The resident size of the old-generation region equals the old generation's used size at every snapshot up to the full collection:

| Hours | Old generation used | Old generation committed | Region resident |
|---|---|---|---|
| 1.02 | 67.0 | 81.3 | 67.0 |
| 2.05 | 72.5 | 81.3 | 72.5 |
| 3.07 | 77.8 | 81.3 | 77.8 |
| 3.58 | 80.6 | 81.3 | 80.6 |
| 4.10 | 59.3 | 97.0 | 81.4 |
| 5.12 | 64.5 | 97.0 | 81.4 |
| 6.02 | 69.0 | 97.0 | 81.4 |
| 7.04 | 74.1 | 97.0 | 81.4 |

- The old generation fills at about 5 MiB an hour. Each page it uses for the first time becomes resident.
- At 3.69 hours of engine uptime the engine ran its one full collection of the run. Use fell from 82 to 58 MiB. The pages stayed resident, so the region stayed at 81.4 MiB.
- The growth did not slow as the region neared its committed size. It rose 2.5 to 2.9 MiB each half hour until it was 0.7 MiB from that size, and then it stopped.
- After the collection the old generation's committed size rose to 97.0 MiB. Use is climbing again at the same rate and was 74.1 MiB at the end, still under the 81.4 MiB already resident. So the region was level for the last 3 hours.
- The live data did not grow: 59.9 MiB used at the start, 59.3 MiB after the full collection.

In the last 2.94 hours (4.10 h to 7.04 h) process memory rose 5.8 MiB. 4.0 MiB of that is the one step named below.

### Process memory against Java's tracked total

Over the whole baseline both rose by about the same amount (+29.4 and +29.8 MiB). They did not move together:

- From 1.02 h to 3.58 h process memory rose 18.0 MiB and the tracked total rose 1.1 MiB. The tracked figure counts heap memory as soon as Java commits it. The process figure counts it only when a page is first used. The heap was committed before the baseline and filled after it.
- At the full collection the tracked total rose by about 27 MiB in one step, because Java committed 23.7 MiB more heap. Only 5 MiB of that became resident.

So nothing here is growth that Java does not track. No tracked category other than the heap, the code cache and one step in "Internal" rose by 1 MiB or more.

### What this shows about the soak, and what it does not

The 12-hour soak of 13 December rose about 6.5 MiB an hour in hours 1 to 4, 0.5 in hours 4 to 8 and 4.8 in hours 8 to 12, with full collections at 4.0 and 11.9 hours that left 58 and 59 MiB. This run shows the same first rise, the same collection and the same level period, and the region that makes them is the old generation.

The numbers show this cause for the growth seen: the engine's old generation fills with short-lived data that only a full collection removes, and Java keeps the pages resident after it collects. It is not a leak of live data.

The run does not show a ceiling. By these numbers the region should rise again when use passes 81.4 MiB, at about 8.5 hours, and stop near the committed 97 MiB. That is a reading of the numbers, not something seen. The run ended at 7 hours, and the soak ended at its second full collection.

### Limits of this run

- One extra reading was taken at 6.38 hours (`jcmd VM.info`, `Compiler.codecache`, `VM.metaspace`) to get the address ranges. Java's "Internal" category rose 4.0 MiB between the snapshots at 6.02 h and 6.53 h, and process memory rose 4.1 MiB in the same half hour. The timing fits that reading. It was not tested.
- The engine here is not the soak's engine exactly (tracking and the `/tmp` volume).
- Host free memory was recorded only from 08:12 to 08:47, the last 35 minutes. The lowest was 10.1 GB. For the whole run the Docker VM's counters stand in: the engine's memory pressure total was 0 at 6.5 hours, the VM swapped nothing in or out, no process was killed for memory, and the VM did not restart. The VM's kernel log could not be read.
- No cycle ran slow. The 55 cycles took 441 or 472 seconds each (472 on seed 1, 441 on seed 2). The engine's slowest answer was 360 ms, in cycle 1.

### Guard added after the run

`lab\soak.ps1`, `lab\test.ps1` and the soak driver now refuse to start when the engine has tracking on. `lab\driver\tracking.py` reads the engine's own Java command line and its container's Java variables. It also refuses when the engine cannot be read. It answered "on" against the running diagnosis engine, and both scripts refused against the stopped lab. The "off" answer was run in the unit tests only, not on a live engine.

No limit and no engine setting was changed. Any fix is Ehi's decision.

## Cause test, 15 December 2026

This was a diagnostic run. It is not a soak and gives no pass or fail. All data is synthetic.

**Question.** The run of 14 December pointed at the Java heap: pages of the heap that Java had already
claimed were used for the first time, hour after hour. If that is the cause, an engine whose heap pages are
all used from the start should show no such rise.

**Setup.** The diagnosis setup of 14 December with one change (`lab\compose.pretouch.yaml`): `-Xms512m` and
`-XX:+AlwaysPreTouch`. The `-Xmx` value was read from the running diagnosis engine first (`jcmd VM.flags`:
maximum heap 512 MiB, initial heap 16 MiB). Same load, same two seeds, wiped volumes, 6 hours, a snapshot
every 30 minutes. One address-range reading (`jcmd VM.info`) right after the 1-hour baseline and no other
extra reading. Start it with `lab\engine-diagnosis.ps1 -Hours 6 -HeapPreTouch`.

**The run.** 01:17 to 07:19, 6.02 hours, 47 load cycles with no problem, 2,820 source messages, 5,640 monitor
rows of 5,640 expected, 0 doubled, 6 prunings with no problem, 14 of 14 snapshots read. The baseline is the
snapshot at 1.02 hours. The last is at 6.02 hours.

### Result

| Figure | At 1.02 h | At 6.02 h | Change | 14 December, same hours |
|---|---|---|---|---|
| Process memory (the soak's figure) | 734.3 MiB | 741.2 MiB | +6.8 MiB | +25.0 MiB |
| Java's tracked total | 676.4 MiB | 684.1 MiB | +7.8 MiB | |
| Heap region, resident | 512.0 MiB | 512.0 MiB | 0 | +18.6 MiB at 7.04 h |
| Threads | 81 | 80 | -1 | |
| In the shared `/tmp` | 52 kB | 52 kB | 0 | |

The memory rule's fit over the same 5.0 hours after the warm-up, for reading only:

| Run | Fitted rise | Per hour |
|---|---|---|
| 14 December (heap grows as needed) | 26.1 MiB | 5.20 MiB |
| 15 December (heap touched at start) | 6.5 MiB (6.1 MiB without the samples before the 1.02 h step below) | 1.29 MiB |

The 12-hour soak's limit for the engine was 16.4 MiB, over 11 fitted hours. This run fitted 5 hours, so the
6.5 MiB is not a soak result. In the last 2 hours the rise was 0.88 MiB an hour (0.58 on 14 December).

The rule's limit is 5% of the average. This engine's average is 738 MiB, so the rule's own limit on this run
would be 36.9 MiB. Touching the heap at start would more than double the limit without the engine being any
better. That matters for any fix built on this setting.

### Is the cause confirmed?

Yes, for the heap part. The heap region stayed at 512.0 MiB resident in all 14 snapshots, and the 18.6 MiB
that the two heap regions added on 14 December is gone. That was about two thirds of that run's growth.

Process memory is not fully level. It still rose 6.8 MiB in 5 hours, and the rise slows:

| Area | Change, 1.02 h to 6.02 h | 14 December, 1.02 h to 7.04 h |
|---|---|---|
| Java heap | 0 | +18.6 MiB |
| Code cache | +4.2 MiB | +4.1 MiB |
| Other anonymous memory | +2.2 MiB | +5.7 MiB (1.7 without the step from my reading) |
| Class space, files, thread stacks | +0.1 MiB | +0.2 MiB |

So what remains is the same size in both runs: compiled code, and a little memory outside the heap. Java's
tracking puts it in Code (+4.7 MiB) and Metaspace (+1.2 MiB). Neither run is long enough to show where the
code cache stops.

### Live heap after each collection

139 collections. The only 3 full collections were in the first seconds of start-up. After the warm-up there
were 108 young collections and no full one, so this run has no reading of live data after a full collection.
Heap in use after a young collection rose from 60 to 65 MiB (0.98 MiB an hour). The old generation went
from 58.5 to 63.7 MiB used, of 341 MiB. At that rate it fills in more than 200 hours. On 14 December the
old generation filled at about 5 MiB an hour: the young generation was smaller there, so more short-lived
data was moved to the old one.

### The five largest regions at the end

| Region | Resident | Label |
|---|---|---|
| `e0000000` | 512.0 MiB | Java heap (both generations, one region) |
| `7e0e9dac1000` | 27.9 MiB | Code cache, profiled code |
| `7e0e5502d000` | 20.1 MiB | Not labelled: outside the heap, class space and code cache, too big for a thread stack |
| `7e0e53ef6000` | 16.5 MiB | Not labelled, the same way |
| `7e0ea56a9000` | 15.8 MiB | Code cache, non-profiled code |

The two unlabelled regions are C library memory or Java's own class data. The readings can't tell which.
The 20.1 MiB one did not change after 0.51 hours.

### Step changes

- **1.02 h, +4.1 MiB in one 30-second sample.** It falls on the address-range reading. Java's "Internal"
  category rose 3.99 MiB between this snapshot and the next and then stayed. On 14 December the same
  3.99 MiB appeared at the one time that reading was taken (6.38 h). So the reading costs about 4 MiB,
  once. It is in the baseline snapshot's process figure, so it is not in the +6.8 MiB.
- **0 to 0.25 h, +9.5 MiB, and 0.50 to 0.58 h, +2.3 MiB.** Start-up and first load, inside the warm-up.
- No step of 1.5 MiB or more in 5 minutes after 1.08 hours.

### Host and speed

- Lowest free host memory: 8.59 GB at 01:18, one minute after the start. 10.0 GB at the end. 723 samples,
  every 30 seconds from the first second. It did not go under the 8 GB floor.
- Every cycle took 472 seconds on seed 1 or 441 on seed 2, as on 14 December. Engine reply time: median
  47 to 63 ms, 95th percentile 78 to 156 ms, highest 343 ms.

### After the run

The lab was stopped with its volumes kept. The plain engine was started once more on those volumes and
`lab\driver\tracking.py` answered "off" (exit 0) against it. Then the lab was stopped again. No limit and
no other setting was changed. The soak is still marked as failed.

Logs: `lab\logs\cause-test-2026-12-15\` (not in the repo).

## The memory rule from 13 December 2026

The soak of 12 December failed the first rule and stays failed. That rule read one figure per container, the one `docker stats` prints. The figure holds file cache and shared buffers, so it could not tell a database filling its cache from a process that keeps allocating. Ehi agreed a new rule on 13 December 2026. It was written, with its limits, before any run under it. It is in `lab/driver/memrule.py`.

- **Process memory is judged, for each container by itself.** After the first hour, a straight line is fitted to the container's process memory. Its rise over the rest of the run must be within 5% of the container's average, or within 3 MiB, whichever is larger.
- **Cache is reported. Its slope is not judged.** It is held to ceilings. What a container cannot give back (process memory, shared memory and kernel memory) stays within 90% of its memory limit. Postgres's shared memory stays within 160 MiB (its 128 MB of shared buffers and a quarter). The whole lab's peak stays within 6 GB.
- **A run too short to fit fails.** So does a container with no readings, and a split that was not recorded from the first sample.
- **It is stricter on real growth.** Every container is judged alone, so growth in one cannot hide in the average of nine. On the 12 December numbers the engine (18.5 MiB against 16.0) and Orthanc (14.8 against 3.0) would still fail it.

Who must pass:

| Containers | If one fails |
|---|---|
| Our own services: the listener, the lab RIS, the facility inbox, the gateway, the TLS sidecar | PR #4 is not marked ready. |
| The engine | Our copy destinations and stats channel run inside a client's engine. `lab\engine-growth.ps1` tests whether they cause its growth. If they do, PR #4 is not marked ready. |
| Postgres | It holds the monitor's database, so it is treated as ours. |
| HAPI FHIR and Orthanc | They stand in for client systems. A failure is listed as an open issue with its growth per hour. It does not hold PR #4. |

The soak's result is "pass" only when every container passes, HAPI and Orthanc included. `blocking_failures` in `soak-result.json` leaves those two out.

**The rule's control.** `tests/test_lab_memrule.py` runs the rule on made-up series: a container that keeps allocating must fail, and one whose file cache alone grows must pass. `lab\driver\memrule_control.py` does the same on two real containers, which are not the lab. One keeps 1 MiB more every 4 seconds. The other writes and reads files and keeps nothing. Run on 13 December 2026 (6 minutes, 72 samples, a 1-minute warm-up): the allocator's process memory rose 74.0 MiB against a limit of 3.0 and failed; the reader's process memory rose 0.0 MiB and passed, while its file cache grew 88.0 MiB. By Docker's one figure, which the first rule read, the reader went from 6.0 to 96.3 MiB, so the first rule would have failed it.

What else the soak now records and checks:

- **The split, from the first sample.** Every 30 seconds, for all nine containers: process memory, shared memory, file cache, kernel memory. It is read from the Docker engine's own API (`lab/driver/dockerapi.py`, GET requests only). The soak stops before its first message if the split cannot be read for every container.
- **Open Postgres connections**, every 30 seconds, by database, user and state. The listener and the lab RIS now share a fixed pool of two connections each (`monitor/dbpool.py`), in place of one connection per thread. The check: neither role is ever seen with more than two open. A role that is never seen connected fails the check.
- **Java heap after each garbage collection**, for the engine and HAPI, from `-Xlog:gc` lines in their logs. Reported, not judged. It tells a heap still filling toward its limit from one that keeps growing.
- **Orthanc's cache.** Orthanc keeps recently used files in RAM, 128 MB by default (`MaximumStorageCacheSize`, from Orthanc's own `Configuration.json`). On 12 December it was still filling. The lab now sets it to 16 MB.
- **The engine's database once the pruner runs.** Once an hour, between two cycles, the soak moves the stored messages back two days and runs the engine's pruner, as C8 does. The check, fixed before the run: from the second pruning on, the database's size before each pruning is never more than 10% over its size before the second. Four prunings are the fewest it will judge.

## The engine's rule: two parts (proposed 18 December 2026, approved 19 December 2026)

**Status: approved.** Ehi approved it on 19 December 2026, before any run under it. From that date the
soak's engine verdict is this rule. Every other container keeps the rule of 13 December. The 12-hour soak of
13 December stays marked as failed. No limit and no engine setting is changed. The code is at the end of
`lab/driver/memrule.py`, and what the soak reads for it is in `lab/driver/engine_regions.py`.

### What was approved on 19 December, and what was added

- **The rule below, as proposed.** Parts a, b and c.
- **How the soak reads it.** The jcmd container beside the engine and the small shared `/tmp` volume on the
  engine's container, as in the diagnosis (`lab\compose.jcmd.yaml`, `lab\up.ps1 -JcmdAccess`). No Java
  option changes. Tracking stays off, and the guard must still answer "off".
- **An addition: memory by region, in every sample.** Every 30 seconds the soak logs the resident size of
  the code cache and of each other region labelled at the baseline (`lab\logs\soak-engine-regions.tsv`). If
  part b fails, the report says which region grew.
- **Hard limits, unchanged.** What the engine cannot give back stays within 90% of its 1,024 MiB limit
  (922 MiB). The heap's maximum stays 512 MiB: the soak reads it at the baseline and fails the engine if it
  is anything else.

### How each figure is read (fixed on 19 December, before the run)

- **When the baseline is taken.** At the first moment between two cycles after 1 hour, after that hour's
  pruning. The engine is quiet then. The end reading is taken the same way: after the last cycle and its
  pruning.
- **At the baseline, in this order:** `jcmd VM.info` (the address ranges), `jcmd GC.run` (the forced full
  collection), `jcmd GC.heap_info`, then one full copy of the engine's memory regions. `VM.info` cost about
  4 MiB once on 15 December. It is needed to label the code cache, and it is taken before the window.
- **Part a's figure** is the heap in use (both generations) in `GC.heap_info`, asked in the same jcmd
  container right after `GC.run`.
- **Part b's window** starts at the first sample after the baseline reading is done, not at 1 hour exactly.
  That is rule c. It makes the fitted time a few minutes shorter. The other eight containers are fitted
  from 1 hour, as before.
- **The heap's resident size** is every memory region that starts inside the heap's address range, read
  from `/proc/<pid>/smaps` inside the engine's container right after the engine's memory reading.
- **Before the first message** the soak asks jcmd for the Java version only. If jcmd cannot reach the
  engine, the soak does not start. This first contact is 1 hour before the window.
- **Labels.** The heap, the three parts of the code cache, the class space, the class data archive and the
  card table come from `VM.info`. The C library heap and the main stack are the kernel's names. Regions
  with a file behind them are "mapped files". Each region with no name that held 1 MiB or more at the
  baseline is "anonymous at" its address. Every other unnamed region is "other anonymous". Every region is
  counted once.
- **Unnamed regions are added up when the report names what grew.** The C library unmaps and maps them as
  it works. On the saved run of 15 December, 18 MiB left the labelled unnamed regions and 20 MiB appeared
  under "other anonymous", with 2 MiB of real change. The report gives one line for all unnamed regions
  together and keeps each label as detail.

### Why

The runs of 14 and 15 December showed what the engine's rise is made of. About two thirds was the Java heap
using, for the first time, pages it had already claimed. That is not live data: live data after a full
collection was level. Touching the whole heap at start removes that rise, but it takes the engine from about
340 MiB to 738 MiB. The rule's limit is 5% of the average, so the limit would go from 16.4 to 36.9 MiB. That
would loosen the test, so that setting stays out of the soak.

The single figure cannot tell a heap filling toward its fixed maximum from memory that keeps growing. The
proposal reads the two apart and gives each its own limit.

### The rule, for the engine only

The engine runs on its normal settings.

- **a. Heap.** One full collection is forced at the 1-hour baseline and one at the end of the run. Live data
  after the second must not exceed live data after the first by more than 3 MiB (the rule's floor).
- **b. Outside the heap.** Process memory minus the heap's resident size, over all heap regions, read in the
  same 30-second sample. The rule of 13 December is applied to that figure as it is: the fitted rise after
  the warm-up must be within 5% of the figure's average, or within 3 MiB, whichever is larger.
- **c. One-time costs land before the window.** The heap's address range is read and the first collection is
  forced at the baseline, before the first judged sample.
- The engine passes only when both parts pass. A missing reading fails: no forced collection, a sample with
  no heap figure (more than 1 in 5 after the warm-up), or a run too short to fit.

The other eight containers keep the rule of 13 December unchanged. So do the ceilings, for the engine too:
what it cannot give back stays within 90% of its 1,024 MiB limit.

### What a soak would need to read it (as proposed on 18 December; see the approval above for what was added)

- **A way to force the collection and read live data:** `jcmd GC.run`, then `jcmd GC.heap_info`. That needs
  the pinned JDK image run beside the engine and the small shared `/tmp` volume on the engine's container,
  as in the diagnosis. No Java option is added, and tracking stays off, so the guard still answers "off".
- **The heap's resident size in every sample:** read from `/proc/<pid>/smaps` inside the engine's container.
  It only reads.
- **The heap's address range** is in `GC.heap_info`. That reading was taken 30 times in the two runs and
  showed no step. The larger `VM.info` reading costs about 4 MiB once and is not needed.
- Two forced collections in 12 hours are an intervention the plain soak did not have. They change when
  garbage is cleared, not how much the engine keeps.

### Applied to the saved runs

`lab\driver\engine_rule_check.py` applies it to a saved run. It reads files only. Two differences from the
rule are in every figure below. The heap's resident size was read every 30 minutes, so between two snapshots
it is taken as a straight line. And no collection was forced in any saved run.

**Part b, outside the heap:**

| Run | Hours fitted | Average | Fitted rise | Part b limit | Within it? |
|---|---|---|---|---|---|
| 14 December, engine as in the soak plus tracking | 6.03 | 219.1 MiB | 7.8 MiB | 11.0 MiB | yes |
| 14 December, up to my extra reading at 6.3 h | 5.30 | 218.4 MiB | 5.2 MiB | 10.9 MiB | yes |
| 15 December, heap touched at start | 5.01 | 226.4 MiB | 6.5 MiB | 11.3 MiB | yes |

The 12-hour soak of 13 December has no reading of the heap's resident size, so part b cannot be applied
to it.

**Part a, heap:** it cannot be judged on any saved run, because no collection was forced. The nearest
readings are the full collections the engine ran by itself, in whole MiB from its log:

| Run | Full collections after the warm-up | Heap in use after each |
|---|---|---|
| 12-hour soak, 13 December | 2, at 3.99 h and 11.94 h | 58 MiB, then 59 MiB |
| 14 December | 1, at 3.69 h | 58 MiB |
| 15 December | 0 | no reading |

**The single rule on the same data, for comparison:**

| Run | Fitted rise | Single-rule limit | Within it? |
|---|---|---|---|
| 12-hour soak, 13 December (11.06 h fitted) | 30.9 MiB | 16.4 MiB | no |
| 14 December (6.03 h fitted) | 27.6 MiB | 16.9 MiB | no |
| 15 December (5.01 h fitted) | 6.5 MiB | 36.9 MiB | yes, because the setting raised the limit |

### Is each part stricter than the single limit of 16.4 MiB?

- **Part a is stricter on live heap data:** 3 MiB against 16.4 MiB.
- **Part b is stricter on everything outside the heap:** about 11 MiB (5% of about 220 MiB) against 16.4 MiB.
- **Together they allow less real growth:** 3 + 11 = 14 MiB against 16.4 MiB.
- **One thing is no longer judged by a slope, and that is looser:** heap pages that are resident but hold no
  live data. On 14 December that was 18.6 MiB of rise. Under the proposal the heap's resident size may rise
  to its fixed maximum of 512 MiB without failing. What bounds it is `-Xmx512m` and the ceiling: 512 MiB of
  heap plus about 230 MiB outside it is 742 MiB, under the ceiling of 922 MiB.

### What the rule does not promise

A pass. Part b's rise on the two runs was 1.0 to 1.3 MiB an hour over 5 to 6 hours. At that rate an 11-hour
fit gives 11 to 14 MiB against a limit of about 11 MiB. The rise slowed in both runs (0.6 to 0.9 MiB an hour
in the last 2 hours), and no run has shown where the code cache stops. A 12-hour soak under this rule could
pass or fail on part b. Part a has never been read as the rule asks.

The rule's control is in `tests/test_lab_memrule.py`: an engine whose heap alone fills must pass, one
whose live data grows 3.1 MiB must fail, one that grows outside the heap must fail, and each missing
reading must fail.

## The 12-hour soak under the approved rule, 19 December 2026

Engine 4.7.0, wiped volumes, the same seeds and load as 13 December (seeds 1 and 2 in turn, 30 exams a
cycle, speed 60, pruning each hour). All data is synthetic. No limit and no Java option was changed. The
run's files are in `lab/logs/soak-2026-12-19-12h/` on the lab machine (not in the repo).

**Result: fail. The engine passes its two-part rule. One stand-in, Orthanc, fails the unchanged rule.**
10 of 11 checks pass. No check that blocks failed. The soak's result is "pass" only when all 11 pass.

### The run

- 12.03 hours, 94 cycles, 0 cycles with a problem.
- 5,640 source messages gave 11,280 monitor rows. 0 lost, 0 doubled.
- 1,430 memory samples and 1,430 region samples. 0 readings missed.
- Whole-lab peak 1,662 MiB against the 6,144 MiB budget. No container reached its ceiling.

### The engine, by the two-part rule

| Part | Reading | Limit | Result |
|---|---|---|---|
| a. Heap in use right after a forced full collection | 57.95 MiB at the baseline (1.02 h), 59.72 MiB at the end (12.03 h): rise 1.77 MiB | 3.0 MiB | pass |
| b. Process memory outside the heap, fitted rise | 6.8 MiB over 10.99 hours (1,307 samples, average 203.8 MiB, 199.91 to 206.82 MiB) | 10.2 MiB (5% of the average) | pass |
| Heap maximum | 512.0 MiB at both readings; largest resident heap 143.17 MiB | must be 512 MiB | held |
| Ceiling | engine peak 356.0 MiB | 922 MiB | held |

Both forced collections emptied the young generation, so each figure for part a is the old generation
alone. The window for part b starts at 3,688 s, when the baseline reading was done.

### Outside the heap, by region

Part b passed, so no region had to be named. The log has the answer anyway. The fitted rises of the
regions add up to 6.8 MiB, the same as part b's figure.

| Region (labeled at the baseline) | Rise, MiB | First to last, MiB |
|---|---|---|
| code cache, non-profiled nmethods | 4.44 | 14.09 to 18.64 |
| all unnamed anonymous regions together | 1.84 | 137.25 to 138.90 |
| code cache, profiled nmethods | 0.46 | 28.22 to 28.89 |
| card table | 0.05 | 0.34 to 0.39 |
| C library heap | 0.01 | 0.66 to 0.67 |
| class space, class data archive, code cache (non-nmethods), mapped files, main stack | 0.00 each | no change |

The code cache is 4.9 of the 6.8 MiB. It was still rising at the end of the run. This run does not show
where it stops.

### The old single figure, for comparison only

The engine's process memory, fitted as one figure, rose 53.7 MiB against a limit of 16.5 MiB. It would
have failed, as it did on 13 December (30.9 MiB against 16.4 MiB). Most of that rise is heap pages that
became resident: the heap's resident size is bounded by its 512 MiB maximum and is not judged by a slope
under the approved rule.

### Every other container, by the unchanged rule

| Container | Rise, MiB | Limit, MiB | Result |
|---|---|---|---|
| postgres | 0.3 | 3.0 | flat |
| monitor-listener, ris, facility-inbox, tls-sidecar, gateway | 0.0 each | 3.0 | flat |
| hapi (stand-in) | 42.0 | 50.9 | flat |
| orthanc (stand-in) | 10.5 | 3.0 | **not flat** |

Orthanc went from 24.13 to 38.60 MiB of process memory (average 36.3 MiB, container limit 512 MiB). On
13 December it rose 10.2 MiB against the same limit and was listed the same way, as an open issue that
does not block. It is a stand-in for a site's image store and is not one of our parts. Its rule was not
changed and nothing was done to it.

### Other checks

- Database connections: our two roles stayed within their pools of 2. Peak for the engine's own role was 12.
- Engine database: 12 prunings. Size before a pruning was at most 21.1 MiB against a limit of 22.7 MiB.
- Memory rule control, run before the soak: pass (the allocator fails at 74.0 MiB against 3.0, the reader passes).

### Limits of this run

- **Tracking.** The saved `VM.info` shows the engine's options as `-Xmx512m -Xlog:gc` after the engine's
  own defaults, with no tracking option. The guard answered "off" in the rehearsal before the run. It was
  not asked again after the run, because the lab was stopped as soon as the soak ended.
- **Container logs were not saved.** The stop removed the containers before their logs were copied. The
  engine's collection log was saved by the soak itself (`soak-gc-oie.tsv`, 972 collections, 7 of them full).
- One run, one engine version, 12 hours.

## Orthanc's memory in the two soaks (read on 19 December from the saved files, no new run)

Orthanc is a stand-in. It failed the unchanged rule on 13 and 19 December. Nothing was changed. The options
at the end are proposals only.

### What its memory did

Process memory at the end of a cycle, in MiB. Both runs give the same curve.

| End of cycle | Hours | 13 December | 19 December |
|---|---|---|---|
| start | 0.0 | 14.90 | 14.91 |
| 4 | 0.5 | 21.77 | 21.79 |
| 8 | 1.0 | 24.23 | 24.20 |
| 16 | 2.0 | 28.80 | 28.83 |
| 24 | 3.1 | 33.33 | 33.29 |
| 32 | 4.1 | 37.59 | 37.59 |
| 40 | 5.1 | 37.97 | 37.90 |
| 55 | 7.0 | 38.20 | 38.34 |
| 70 | 9.0 | 38.25 | 38.61 |
| 94 | 12.0 | 38.46 | 38.60 |

- It climbed about 0.57 MiB a cycle until cycle 32 (4.1 hours). Then it levelled off.
- From hour 5 to the end it rose 0.6 MiB (13 December) and 0.7 MiB (19 December) by the rule's own fit.
  Over the last 6 hours it rose 0.4 MiB in both runs. The limit is 3.0 MiB.
- So the growth did not keep climbing. It also did not reach exactly zero.

### Why "rose 10.5 MiB" is not 38.60 minus 24.13

The rule fits one straight line through every sample after the first hour and reports the line's slope
times the hours: 0.96 MiB an hour over 11.01 hours is 10.5 MiB. The first and last samples in that window
are 24.13 and 38.60 MiB, 14.5 MiB apart. The curve climbs and then goes flat, and a straight line through
such a curve is less steep than the climb. Both figures are right. They measure different things.

### What Orthanc stored

- The soak deletes every study at the start of each cycle (`clear_ris_and_pacs`), so Orthanc never holds
  more than one cycle's images.
- Start of each run: wiped volumes, so 0 studies and 0 instances. This was not read from Orthanc.
- End of the 19 December run, counted in the kept volume: 30 studies, 30 series, 58 instances, 20 patients,
  538,028 bytes. Each instance is about 9.3 KB.
- End of the 13 December run: not counted. Its volume has been wiped since. The run's own file shows 30
  exams imaged in the last cycle, as on 19 December.
- Over each run: 2,820 exams were imaged, stored and deleted.

### Cache settings

- `MaximumStorageCacheSize` is 16 MB, set by the lab (Orthanc's default is 128 MB). The start log does not
  print it, and the running configuration was not saved, so this is the value asked for, not one read back.
- Not set by the lab, so Orthanc's start log gives its defaults: DicomParserCacheSize 256 MB,
  TranscoderCacheSize 256 MB, StorageMemoryCapacity 512 MB, DicomParserMemoryCapacity 256 MB,
  TranscoderMemoryCapacity 256 MB, SequentialDicomReaderWindowCapacity 128 MB.
- No limit on stored patients or on storage size. Disk compression is off. The container's limit is 512 MiB.

### A likely cause, not shown

One cycle stores about 0.51 MiB of images. After 32 cycles that is about 16.4 MiB, and the climb stopped at
cycle 32. That fits the 16 MB storage cache filling up and then staying full. It was not measured. A short
run with a smaller cache would test it: with 2 MB the climb should stop at about cycle 4.

### Options (none applied)

1. **Leave everything.** Orthanc stays an open issue that does not block. The soak's result stays "fail".
2. **Smaller storage cache in the lab (2 MB).** No rule changes. If the cause is right, the cache fills
   inside the first hour and Orthanc passes the unchanged rule. It needs a run to show it. It also tests the cause.
3. **Storage cache off (0).** No rule changes. The stand-in then behaves less like a site's image store.
4. **A rule for a bounded cache, for Orthanc only.** Judge the fitted rise over the last 6 hours, keep the
   3.0 MiB limit and the ceiling. On the two saved runs that gives 0.4 MiB. This is a looser rule and needs approval.
5. **Change what "ready" means.** Mark the pull request ready when no blocking check fails. That is a
   decision about the pull request, not about the rule.

### Option 2 approved (21 December 2026)

Ehi approved option 2. From the soak of 22 December the lab sets `MaximumStorageCacheSize` to 2 MB
(`lab/compose.yaml`). No rule, no limit and no engine option changed. The runs above were made with 16 MB and
stay here as history.

- **Prediction, written before the run:** Orthanc's climb stops by about cycle 4.
- The soak wrapper now saves the configuration Orthanc is running with to `lab/logs/soak-orthanc-config.json`
  before the soak starts, with the registered users blanked. It does not start the soak unless the cache size
  read back is the one asked for. So from this run on the value is read, not assumed.
- If Orthanc is still climbing after cycle 8, the run finishes and is reported. No other fix is tried.

## The 12-hour soak with the 2 MB cache, 22 December 2026

Engine 4.7.0, wiped volumes, the same seeds and load as 13 and 19 December (seeds 1 and 2 in turn, 30 exams
a cycle, speed 60, pruning each hour). All data is synthetic. The one change from 19 December is Orthanc's
storage cache: 2 MB, not 16 MB. No rule, no limit and no Java option was changed. The run's files are in
`lab/logs/soak-2026-12-22-12h/` on the lab machine (not in the repo).

**Result: pass. All 11 checks pass.** No blocking failure and no open issue.

### The run

- 12.03 hours, 94 cycles, 0 cycles with a problem.
- 5,640 source messages gave 11,280 monitor rows. 0 lost, 0 doubled.
- 1,430 memory samples and 1,430 region samples. 0 readings missed.
- Whole-lab peak 1,614 MiB against the 6,144 MiB budget. No container reached its ceiling.

### Before the run

- The wrapper read Orthanc's running configuration from the container and saved it
  (`soak-orthanc-config.json`, registered users blanked). It reads `MaximumStorageCacheSize: 2`, the value
  `lab/compose.yaml` asks for.
- The tracking guard answered "off" before the soak started.

### Orthanc: the prediction held

Process memory at the end of a cycle, in MiB, beside the two 16 MB runs.

| End of cycle | Hours | 13 December (16 MB) | 19 December (16 MB) | 22 December (2 MB) |
|---|---|---|---|---|
| start | 0.0 | 14.90 | 14.91 | 14.90 |
| 1 | 0.1 | | | 18.50 |
| 2 | 0.3 | | | 19.21 |
| 3 | 0.4 | | | 21.14 |
| 4 | 0.5 | 21.77 | 21.79 | 21.86 |
| 5 | 0.6 | | | 21.91 |
| 6 | 0.8 | | | 22.17 |
| 7 | 0.9 | | | 22.19 |
| 8 | 1.0 | 24.23 | 24.20 | 22.21 |
| 16 | 2.0 | 28.80 | 28.83 | 22.57 |
| 24 | 3.1 | 33.33 | 33.29 | 22.87 |
| 32 | 4.1 | 37.59 | 37.59 | 23.00 |
| 40 | 5.1 | 37.97 | 37.90 | 23.18 |
| 55 | 7.0 | 38.20 | 38.34 | 23.34 |
| 70 | 9.0 | 38.25 | 38.61 | 23.59 |
| 94 | 12.0 | 38.46 | 38.60 | 23.54 |

- **The climb stopped at cycle 4, as predicted.** It rose 6.96 MiB in the first four cycles and 0.35 MiB in
  the next four. After cycle 8 it was not climbing: 22.21 MiB at cycle 8 and 23.54 MiB at cycle 94.
- By the unchanged rule the fitted rise is 1.2 MiB over 11.02 hours (1,310 samples, average 23.2 MiB)
  against the 3.0 MiB limit: flat. On 19 December it was 10.5 MiB.
- It did not reach exactly zero. From hour 5 the fitted rise is 0.4 MiB and from hour 6 it is 0.3 MiB. The
  16 MB runs showed the same small drift after their climb ended (0.6 and 0.7 MiB from hour 5).
- The largest sample of the run was 23.77 MiB. The container's limit is 512 MiB.
- So the cause proposed on 19 December is supported: the climb was the storage cache filling. This is one
  run with one cache size.

### The engine, by the two-part rule

| Part | Reading | Limit | Result |
|---|---|---|---|
| a. Heap in use right after a forced full collection | 58.07 MiB at the baseline (1.02 h), 59.34 MiB at the end (12.03 h): rise 1.27 MiB | 3.0 MiB | pass |
| b. Process memory outside the heap, fitted rise | 6.4 MiB over 10.99 hours (1,307 samples, average 204.6 MiB, 200.55 to 207.58 MiB) | 10.2 MiB (5% of the average) | pass |
| Heap maximum | 512.0 MiB at both readings; largest resident heap 142.07 MiB | must be 512 MiB | held |
| Ceiling | engine peak 355.6 MiB | 922 MiB | held |

Both forced collections emptied the young generation, so each figure for part a is the old generation
alone. The window for part b starts at 3,688 s, when the baseline reading was done.

### Outside the heap, by region

The fitted rises of the regions add up to 6.45 MiB, against part b's 6.4 MiB.

| Region (labeled at the baseline) | Rise, MiB | First to last, MiB |
|---|---|---|
| code cache, non-profiled nmethods | 4.47 | 13.95 to 18.76 |
| all unnamed anonymous regions together | 1.78 | 138.49 to 140.18 |
| code cache, profiled nmethods | 0.13 | 27.79 to 28.24 |
| card table | 0.05 | 0.34 to 0.39 |
| C library heap, code cache (non-nmethods) | 0.01 each | 0.66 to 0.67, 1.44 to 1.45 |
| class space, class data archive, mapped files, main stack | 0.00 each | no change |

### The code cache on its own

Resident size of the three code cache regions, in MiB, at each hour.

| Hours | Non-profiled | Profiled | Non-nmethods | Total |
|---|---|---|---|---|
| 0 | 7.55 | 21.24 | 1.26 | 30.05 |
| 1 | 13.88 | 27.48 | 1.44 | 42.80 |
| 2 | 14.46 | 28.00 | 1.44 | 43.90 |
| 3 | 15.02 | 28.00 | 1.44 | 44.46 |
| 4 | 15.97 | 28.00 | 1.45 | 45.42 |
| 5 | 16.32 | 28.05 | 1.45 | 45.82 |
| 6 | 16.85 | 28.05 | 1.45 | 46.35 |
| 7 | 17.27 | 28.05 | 1.45 | 46.77 |
| 8 | 17.49 | 28.05 | 1.45 | 46.99 |
| 9 | 17.65 | 28.05 | 1.45 | 47.15 |
| 10 | 17.86 | 28.05 | 1.45 | 47.36 |
| 11 | 18.13 | 28.09 | 1.45 | 47.67 |
| 12 | 18.76 | 28.24 | 1.45 | 48.45 |

- The code cache is 4.6 of the 6.4 MiB that part b measured. The three regions' fitted rises sum to 4.61 MiB.
- Its growth slowed from about 0.7 MiB an hour (hours 1 to 7) to about 0.2 MiB an hour (hours 7 to 11),
  then rose 0.78 MiB in the last hour. It was still rising at the end, as on 19 December. This run does
  not show where it stops.
- It is inside part b, which passed. It has no limit of its own.

### The old single figure, for comparison only

The engine's process memory, fitted as one figure, rose 50.6 MiB against a limit of 16.5 MiB (53.7 MiB on
19 December). The engine is not judged by this figure.

### Every other container, by the unchanged rule

| Container | Rise, MiB | Limit, MiB | Result |
|---|---|---|---|
| postgres | 0.3 | 3.0 | flat |
| monitor-listener | 0.1 | 3.0 | flat |
| ris, facility-inbox, tls-sidecar, gateway | 0.0 each | 3.0 | flat |
| hapi (stand-in) | 38.5 | 49.1 | flat |
| orthanc (stand-in) | 1.2 | 3.0 | flat |

### Other checks

- Database connections: our two roles stayed within their pools of 2. Peak for the engine's own role was 10.
- Engine database: 12 prunings. Size before a pruning was at most 21.1 MiB against a limit of 22.8 MiB.
- The engine's collection log has 968 collections, 7 of them full.

### What the wrapper did after the run

- It saved the logs of 9 of 9 containers to `soak-containers/` before the lab was stopped. The TLS
  sidecar's file is empty: that container wrote nothing to its log.
- It asked the tracking guard again before stopping the lab. The guard answered "off".
- It then stopped the lab and kept the data volumes.

Both gaps listed under "Limits of this run" for 19 December are closed in this run.

### Limits of this run

- One run, one engine version, one cache size, 12 hours.
- The memory rule's control (the allocator that must fail) was not run again before this soak. Its last
  run was 19 December. The rule's code has not changed since.
- Orthanc's small drift after the climb and the code cache's rise are both still present at 12 hours.
  Both are inside limits that passed.

## Decisions of 13 December 2026

- **Reject modes.** "move-on" is the lab's default, because it is the engine's own default. "block" stays a tested option. In Paste 2, M04 runs on "move-on", and M03 must catch "block".
- **The pruner keeps errored messages** (`pruneErroredMessages` stays off). Errored messages are evidence that M04 and staff need. The shared exports stay as they are.
- **C8 counts only its own messages.** Before it sends anything, it marks the last message the engine has stored in each channel. Only messages after the mark are aged, pruned and checked. Wiping the volumes first stays in the runbook as a fallback.

## Limits found

- The engine's shortest keep period is one whole day. The volume test moves the stored dates of some test messages back two days, in the lab engine's own database, to give the pruner work. That is test set-up, not something to do to a client's engine.
- **The pruner keeps errored messages.** Each channel's pruning settings hold `pruneErroredMessages`, and the engine fills it in as false. A message that a destination rejected in `move-on` mode ends as an error, so the pruner never removes it. Found on 12 December 2026: four results rejected in trial runs were still stored after the pruner ran, and the volume test (C8) failed on them four times. C8 was not changed. It passes on a lab whose stored messages hold no errored ones, so the full suite is run on freshly wiped volumes. A site that uses "error and move on" keeps every rejected message until someone removes it or turns that setting on.
- The older engines start with a well-known default admin login. `configure.py` replaces it on every start. Engine 4.7.0 no longer starts with it: the lab gives it a generated password at first start.

Hours in `docs/estimate-log.csv`: the estimates are hours for a person. The actual hours are the wall-clock time of the automated session that built each item.

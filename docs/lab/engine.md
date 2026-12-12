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

## Limits found

- The engine's shortest keep period is one whole day. The volume test moves the stored dates of some test messages back two days, in the lab engine's own database, to give the pruner work. That is test set-up, not something to do to a client's engine.
- **The pruner keeps errored messages.** Each channel's pruning settings hold `pruneErroredMessages`, and the engine fills it in as false. A message that a destination rejected in `move-on` mode ends as an error, so the pruner never removes it. Found on 12 December 2026: four results rejected in trial runs were still stored after the pruner ran, and the volume test (C8) failed on them four times. C8 was not changed. It passes on a lab whose stored messages hold no errored ones, so the full suite is run on freshly wiped volumes. A site that uses "error and move on" keeps every rejected message until someone removes it or turns that setting on.
- The older engines start with a well-known default admin login. `configure.py` replaces it on every start. Engine 4.7.0 no longer starts with it: the lab gives it a generated password at first start.

Hours in `docs/estimate-log.csv`: the estimates are hours for a person. The actual hours are the wall-clock time of the automated session that built each item.

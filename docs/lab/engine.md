# The lab's interface engine

Synthetic lab. Not a client system.

The engine is Open Integration Engine 4.5.2, the open-source fork of Mirth Connect. `lab/engine/configure.py` sets it up through the engine's REST API. Nothing is clicked by hand. The script:

1. waits for the API on `127.0.0.1:8443`;
2. replaces the default admin password with the generated one from `lab/.env`, then checks that the default login no longer works;
3. creates or updates three channels and deploys them;
4. saves each channel's export to `lab/engine/channels/`.

The exports hold container names and ports. They hold no password, key or token.

## Channels

| Channel | Listens on | Destination 1 | Destination 2 |
|---|---|---|---|
| Orders | MLLP, port 6661 | `to-ris`: the lab RIS, `ris:6700` | `copy-to-monitor` |
| Results | MLLP, port 6662 | `to-facility-inbox`: `facility-inbox:6701` | `copy-to-monitor` |
| Outcomes | another channel only (a Channel Reader) | `copy-to-monitor` | |

- Each destination runs in its own chain. A slow RIS does not hold back the monitor's copy, and a monitor that is down does not hold back the RIS.
- Every destination has its queue on. It tries once, and if that fails it tries again every second, in order, with no limit. A reply of AE or AR, no reply, or a closed link all count as a failure.
- The source replies to the sender as soon as the engine has stored the message.
- Messages are stored in the engine's own database (`oie`), because a queue needs them.

## How the monitor sees each delivery outcome

The monitor must see whether the RIS or the facility inbox took each message, and when. The lab uses the destination's own acknowledgment.

1. `to-ris` and `to-facility-inbox` each have a response step. When a reply comes back, the step hands the reply, as it is, to the Outcomes channel.
2. Outcomes sends it to the monitor over the same encrypted link as the copies.
3. The monitor stores it like any message. It keeps the code (MSA-1: AA, AE or AR), the control ID it answers (MSA-2), and three times: when the destination wrote the reply (MSH-7), and when the monitor received it on the lab clock and on the host clock.

So for one order the monitor holds two rows: the copy, and the RIS's reply. A resend that is answered again gives one more reply row.

**A timeout has no reply to forward.** The monitor knows a timeout by what is missing: it holds the copy and no reply for it. That is the same test as "result never reached the facility", so the missing-reply timers of the message scenarios cover it. A second source for that case is the engine's status API, which shows the destination's queue.

Why this method, and not the alternatives:

- **Polling the engine's message API** would give the same facts. But the open-source engine has no read-only user. Every user is an administrator. The monitor would hold an admin login to a client-like system, which is the opposite of a safe connection.
- **Reading the engine's database** has the same problem, and ties the monitor to one engine's tables.
- The forwarded reply needs no login on the engine at all. The monitor only listens.

## The encrypted link

The open-source engine's TCP sender has no TLS. So the engine sends plain MLLP to `127.0.0.1:6670`, where a small nginx container (`tls-sidecar`) listens. The sidecar shares the engine's network namespace, so the plain-text hop never leaves the engine's own loopback. The sidecar opens a TLS link to the monitor listener at `172.30.77.10:6671`:

- TLS 1.2 or newer;
- the sidecar checks the listener's certificate against the lab CA and the name `monitor-listener`;
- the sidecar shows a client certificate, and the listener refuses any client without one.

The listener has no plain-text mode. A plain-text client gets no reply and the link is closed.

One thing to know: the sidecar must restart whenever the engine restarts, because the engine gets a new network namespace. `lab/compose.yaml` says so (`depends_on` with `restart: true`), and `docker compose restart oie` then restarts both. During this work the engine was restarted with a sidecar left behind. All 120 monitor copies of a day waited in the engine's queue. They were delivered, none lost and none doubled, as soon as the sidecar was restarted.

## Counting

`GET /api/channels/statuses` gives, for each connector, how many messages it sent and how many are queued now. The connection tests add up `SENT` on the three `copy-to-monitor` connectors and compare the sum with the monitor's stored rows.

## Limits found

- The engine's "remove all messages" API call hung the engine's API once in this work. The lab does not use it. Tests zero the engine's counts instead.
- **A monitor that is down slows the sender's acknowledgment.** With the listener stopped, the engine's reply to the sender took about 2 seconds, up from about 0.2 seconds. The source waits for every destination's first try before it replies, and the first try to the monitor waits 2 seconds for the sidecar to give up. Nothing was lost. It is an open design point: the monitor should add no delay to the client's own traffic.
- The engine's default admin login is `admin` with a well-known password until `configure.py` runs. `lab\up.ps1` runs it every time.

Hours in `docs/estimate-log.csv`: the estimates are hours for a person. The actual hours are the wall-clock time of the automated session that built each item.

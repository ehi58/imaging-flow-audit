"""Configure the lab's interface engine through its REST API.

    .venv/Scripts/python lab/engine/configure.py              load the saved channel exports
    .venv/Scripts/python lab/engine/configure.py --generate   build the channels from the templates below, then save the exports

It waits for the engine, makes sure the admin login is the generated one from
lab/.env and that the default login does not work, loads four channels, turns on
the data pruner, deploys, and checks that every channel started.

An import that answers HTTP 200 proves nothing. Mirth Connect 3.12.0 answered 200
to exports saved by engine 4.7.0 and stored empty, invalid channels. So after every
import this script reads each channel back and compares its name, its source and
its destinations with the file it sent. After the deploy it checks that every
channel is deployed and started, and every destination with it.

    .venv/Scripts/python lab/engine/configure.py --on-reject block

The lab has two modes for a message its destination rejects (AE or AR):
  move-on   "error and move on": the engine ends the message as an error and sends
            the next one. The rejected message is dropped. This is what the engine
            does with the saved exports as they are, and it is the lab's default.
  block     the engine keeps the rejected message at the head of the queue and sends
            it again every second, in order, with no limit. Every message behind it
            waits.
Real sites use both. "block" is a small edit to the reply step of the two
destinations, made when the channels are loaded. The saved exports do not change.

(Measured on 12 December 2026: with the saved exports, a destination's AE ended the
message as an error at the first try. It was not sent again, and the messages behind
it were delivered. A link that is down, or no reply, is different: those are queued
and retried in both modes.)

The lab has three engines (ENGINES). One is up at a time; lab/run/engine names
it. The channel XML is written with the version label of the oldest one, and
the newer engines migrate it when they import it. The exports hold container
names and ports. They hold no secret. docs/lab/engine.md explains the design.

The channel XML below is written for this lab from the engine's public
documentation and from exports of the running engine.
"""
from __future__ import annotations

import argparse
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape, unescape

import requests
import urllib3

LAB = Path(__file__).resolve().parents[1]
API = "https://127.0.0.1:8443/api"
OUT = LAB / "engine" / "channels"
ENGINE_FILE = LAB / "run" / "engine"
REJECT_FILE = LAB / "run" / "on-reject"
PARTS_FILE = REJECT_FILE.with_name("monitor-parts")   # "with" or "without": which channels the engine was loaded with last
ON_REJECT = ("move-on", "block")
DEFAULT_ON_REJECT = "move-on"    # the saved exports as they are

# The lab's engines. "main" is the lab's engine. The other two are version-test targets only:
# they have known flaws, and run only for the version test, on 127.0.0.1, with synthetic data.
ENGINES = {
    "oie-4.7.0": {"label": "Open Integration Engine 4.7.0", "compose": [], "role": "main", "version": "4.7.0"},
    "oie-4.5.2": {"label": "Open Integration Engine 4.5.2", "compose": ["compose.oie-4.5.2.yaml"], "role": "version test", "version": "4.5.2"},
    "mirth-3.12.0": {"label": "Mirth Connect 3.12.0", "compose": ["compose.mirth-3.12.0.yaml"], "role": "version test", "version": "3.12.0"},
}
MAIN_ENGINE = "oie-4.7.0"
V = "3.12.0"   # the version label on the channel XML: the oldest engine the lab tests

# Fixed IDs, so a second run updates the same channels.
ORDERS, RESULTS, OUTCOMES, STATS = (str(uuid.uuid5(uuid.NAMESPACE_URL, f"imaging-lab/{n}")) for n in ("orders", "results", "outcomes", "stats"))
CHANNEL_FILES = {ORDERS: "orders", RESULTS: "results", OUTCOMES: "outcomes", STATS: "stats"}
MONITOR_HOST, MONITOR_PORT = "127.0.0.1", 6670  # the TLS sidecar, on the engine's own loopback
RETRY_MS = 1000
STATS_EVERY_MS = 60000   # the stats channel pushes every real minute
PRUNE_DAYS = 1           # the shortest keep period the engine takes: whole days


def env() -> dict[str, str]:
    out = {}
    for line in (LAB / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k] = v
    return out


def active_engine() -> str:
    """The engine lab\\up.ps1 started last."""
    name = ENGINE_FILE.read_text(encoding="utf-8").strip() if ENGINE_FILE.exists() else MAIN_ENGINE
    if name not in ENGINES:
        raise SystemExit(f"lab/run/engine names an engine the lab does not know: {name!r}")
    return name


# ---------------------------------------------------------------- channel XML

HL7 = "com.mirth.connect.plugins.datatypes.hl7v2"


def _datatype(tag: str) -> str:
    return f"""<{tag} class="{HL7}.HL7v2DataTypeProperties" version="{V}">
  <serializationProperties class="{HL7}.HL7v2SerializationProperties" version="{V}">
    <handleRepetitions>true</handleRepetitions><handleSubcomponents>true</handleSubcomponents><useStrictParser>false</useStrictParser><useStrictValidation>false</useStrictValidation><stripNamespaces>false</stripNamespaces><segmentDelimiter>\\r</segmentDelimiter><convertLineBreaks>true</convertLineBreaks>
  </serializationProperties>
  <deserializationProperties class="{HL7}.HL7v2DeserializationProperties" version="{V}">
    <useStrictParser>false</useStrictParser><useStrictValidation>false</useStrictValidation><segmentDelimiter>\\r</segmentDelimiter>
  </deserializationProperties>
  <batchProperties class="{HL7}.HL7v2BatchProperties" version="{V}"><splitType>MSH_Segment</splitType><batchScript></batchScript></batchProperties>
  <responseGenerationProperties class="{HL7}.HL7v2ResponseGenerationProperties" version="{V}">
    <segmentDelimiter>\\r</segmentDelimiter><successfulACKCode>AA</successfulACKCode><successfulACKMessage></successfulACKMessage><errorACKCode>AE</errorACKCode><errorACKMessage>The engine could not process the message.</errorACKMessage><rejectedACKCode>AR</rejectedACKCode><rejectedACKMessage>The engine rejected the message.</rejectedACKMessage><msh15ACKAccept>false</msh15ACKAccept><dateFormat>yyyyMMddHHmmss.SSS</dateFormat>
  </responseGenerationProperties>
  <responseValidationProperties class="{HL7}.HL7v2ResponseValidationProperties" version="{V}">
    <successfulACKCode>AA,CA</successfulACKCode><errorACKCode>AE,CE</errorACKCode><rejectedACKCode>AR,CR</rejectedACKCode><validateMessageControlId>true</validateMessageControlId><originalMessageControlId>Destination_Encoded</originalMessageControlId><originalIdMapVariable></originalIdMapVariable>
  </responseValidationProperties>
</{tag}>"""


def _transformer(tag: str, script: str | None = None) -> str:
    step = ""
    if script:
        step = f"""<com.mirth.connect.plugins.javascriptstep.JavaScriptStep version="{V}"><name>forward the reply to the monitor</name><sequenceNumber>0</sequenceNumber><enabled>true</enabled><script>{escape(script)}</script></com.mirth.connect.plugins.javascriptstep.JavaScriptStep>"""
    return f"""<{tag} version="{V}"><elements>{step}</elements><inboundDataType>HL7V2</inboundDataType><outboundDataType>HL7V2</outboundDataType>
{_datatype("inboundProperties")}
{_datatype("outboundProperties")}
</{tag}>"""


RESOURCES = '<resourceIds class="linked-hash-map"><entry><string>Default Resource</string><string>[Default Resource]</string></entry></resourceIds>'
MLLP = """<transmissionModeProperties class="com.mirth.connect.plugins.mllpmode.MLLPModeProperties"><pluginPointName>MLLP</pluginPointName><startOfMessageBytes>0B</startOfMessageBytes><endOfMessageBytes>1C0D</endOfMessageBytes><useMLLPv2>false</useMLLPv2><ackBytes>06</ackBytes><nackBytes>15</nackBytes><maxRetries>2</maxRetries></transmissionModeProperties>"""


def _source_props(*, response: str = "Auto-generate (After source transformer)", wait: bool = True) -> str:
    """`wait` false turns the source queue on: the source takes the message and replies before any destination runs."""
    return f"""<sourceConnectorProperties version="{V}"><responseVariable>{response}</responseVariable><respondAfterProcessing>{str(wait).lower()}</respondAfterProcessing><processBatch>false</processBatch><firstResponse>false</firstResponse><processingThreads>1</processingThreads>{RESOURCES}<queueBufferSize>1000</queueBufferSize></sourceConnectorProperties>"""


def tcp_source(port: int) -> str:
    return f"""<sourceConnector version="{V}"><metaDataId>0</metaDataId><name>sourceConnector</name>
<properties class="com.mirth.connect.connectors.tcp.TcpReceiverProperties" version="{V}"><pluginProperties/>
<listenerConnectorProperties version="{V}"><host>0.0.0.0</host><port>{port}</port></listenerConnectorProperties>
{_source_props()}
{MLLP}
<serverMode>true</serverMode><remoteAddress></remoteAddress><remotePort></remotePort><overrideLocalBinding>false</overrideLocalBinding><reconnectInterval>5000</reconnectInterval><receiveTimeout>0</receiveTimeout><bufferSize>65536</bufferSize><maxConnections>20</maxConnections><keepConnectionOpen>true</keepConnectionOpen><dataTypeBinary>false</dataTypeBinary><charsetEncoding>UTF-8</charsetEncoding><respondOnNewConnection>0</respondOnNewConnection><responseAddress></responseAddress><responsePort></responsePort>
</properties>
{_transformer("transformer")}
<filter version="{V}"><elements/></filter>
<transportName>TCP Listener</transportName><mode>SOURCE</mode><enabled>true</enabled><waitForPrevious>true</waitForPrevious></sourceConnector>"""


def channel_reader_source(*, wait: bool = False) -> str:
    # Source queue on (wait false): handing a reply to this channel only stores it. It never waits for the monitor.
    return f"""<sourceConnector version="{V}"><metaDataId>0</metaDataId><name>sourceConnector</name>
<properties class="com.mirth.connect.connectors.vm.VmReceiverProperties" version="{V}"><pluginProperties/>
{_source_props(response="None", wait=wait)}
</properties>
{_transformer("transformer")}
<filter version="{V}"><elements/></filter>
<transportName>Channel Reader</transportName><mode>SOURCE</mode><enabled>true</enabled><waitForPrevious>true</waitForPrevious></sourceConnector>"""


# The stats channel's script. It runs inside the engine every real minute and writes one small
# HL7-shaped message: an MSH segment, then one ZST segment per connector of every deployed channel.
# ZST fields: 1 set ID, 2 channel ID, 3 channel name, 4 connector ID (0 is the source), 5 connector
# name, 6 state, 7 received, 8 filtered, 9 queued, 10 sent, 11 errored. Times are real UTC.
# It asks the engine which channels are deployed, so a channel added later is counted too.
STATS_SCRIPT = """var MAX_CONNECTOR_ID = 50;
var NAMES = __NAMES__;
function two(n) { return (n < 10 ? '0' : '') + n; }
function clean(v) { return String(v == null ? '' : v).replace(/[|^~\\\\&\\r\\n]/g, ' '); }
function count(v) { return v == null ? '' : String(v); }
var now = new Date();
var stamp = '' + now.getUTCFullYear() + two(now.getUTCMonth() + 1) + two(now.getUTCDate()) + two(now.getUTCHours()) + two(now.getUTCMinutes()) + two(now.getUTCSeconds()) + '+0000';
var out = 'MSH|^~\\\\&|ENGINE-STATS|ENGINE|MONITOR|MONITOR|' + stamp + '||ZST^Z01|STA' + now.getTime() + '|P|2.5.1\\r';
var ids = ChannelUtil.getDeployedChannelIds();
var n = 0;
for (var i = 0; i < ids.size(); i++) {
    var id = String(ids.get(i));
    var name = clean(ChannelUtil.getDeployedChannelName(id));
    for (var c = 0; c <= MAX_CONNECTOR_ID; c++) {
        var state = ChannelUtil.getConnectorState(id, c);
        if (state == null) { continue; }
        n++;
        var label = NAMES[id + ':' + c] || (c == 0 ? 'source' : 'destination ' + c);
        out += 'ZST|' + n + '|' + id + '|' + name + '|' + c + '|' + clean(label) + '|' + clean(state) + '|' +
            count(ChannelUtil.getReceivedCount(id, c)) + '|' + count(ChannelUtil.getFilteredCount(id, c)) + '|' +
            count(ChannelUtil.getQueuedCount(id, c)) + '|' + count(ChannelUtil.getSentCount(id, c)) + '|' +
            count(ChannelUtil.getErrorCount(id, c)) + '\\r';
    }
}
return out;"""


def js_reader_source(script: str, every_ms: int) -> str:
    days = "".join("<boolean>false</boolean>" for _ in range(8))
    return f"""<sourceConnector version="{V}"><metaDataId>0</metaDataId><name>sourceConnector</name>
<properties class="com.mirth.connect.connectors.js.JavaScriptReceiverProperties" version="{V}"><pluginProperties/>
<pollConnectorProperties version="{V}"><pollingType>INTERVAL</pollingType><pollOnStart>true</pollOnStart><pollingFrequency>{every_ms}</pollingFrequency><pollingHour>0</pollingHour><pollingMinute>0</pollingMinute><cronJobs/>
<pollConnectorPropertiesAdvanced><weekly>true</weekly><inactiveDays>{days}</inactiveDays><dayOfMonth>1</dayOfMonth><allDay>true</allDay><startingHour>8</startingHour><startingMinute>0</startingMinute><endingHour>17</endingHour><endingMinute>0</endingMinute></pollConnectorPropertiesAdvanced></pollConnectorProperties>
{_source_props(response="None")}
<script>{escape(script)}</script>
</properties>
{_transformer("transformer")}
<filter version="{V}"><elements/></filter>
<transportName>JavaScript Reader</transportName><mode>SOURCE</mode><enabled>true</enabled><waitForPrevious>true</waitForPrevious></sourceConnector>"""


# The destination's own acknowledgment goes to the monitor as it is, through the Outcomes channel.
FORWARD = f"""var reply = response.getMessage();
if (reply != null && String(reply).indexOf('MSA|') >= 0) {{
    router.routeMessageByChannelId('{OUTCOMES}', String(reply));
}}"""


def tcp_destination(meta_id: int, name: str, host: str, port: int, *, forward_reply: bool = False, try_first: bool = True) -> str:
    """`try_first` false is "queue always": the source never tries the send itself. A queue thread sends in the background."""
    return f"""<connector version="{V}"><metaDataId>{meta_id}</metaDataId><name>{name}</name>
<properties class="com.mirth.connect.connectors.tcp.TcpDispatcherProperties" version="{V}"><pluginProperties/>
<destinationConnectorProperties version="{V}"><queueEnabled>true</queueEnabled><sendFirst>{str(try_first).lower()}</sendFirst><retryIntervalMillis>{RETRY_MS}</retryIntervalMillis><regenerateTemplate>false</regenerateTemplate><retryCount>0</retryCount><rotate>false</rotate><includeFilterTransformer>false</includeFilterTransformer><threadCount>1</threadCount><threadAssignmentVariable></threadAssignmentVariable><validateResponse>true</validateResponse>{RESOURCES}<queueBufferSize>1000</queueBufferSize><reattachAttachments>true</reattachAttachments></destinationConnectorProperties>
{MLLP}
<serverMode>false</serverMode><remoteAddress>{host}</remoteAddress><remotePort>{port}</remotePort><overrideLocalBinding>false</overrideLocalBinding><localAddress>0.0.0.0</localAddress><localPort>0</localPort><sendTimeout>5000</sendTimeout><bufferSize>65536</bufferSize><maxConnections>10</maxConnections><keepConnectionOpen>false</keepConnectionOpen><checkRemoteHost>false</checkRemoteHost><responseTimeout>5000</responseTimeout><ignoreResponse>false</ignoreResponse><queueOnResponseTimeout>true</queueOnResponseTimeout><dataTypeBinary>false</dataTypeBinary><charsetEncoding>UTF-8</charsetEncoding><template>${{message.encodedData}}</template>
</properties>
{_transformer("transformer")}
{_transformer("responseTransformer", FORWARD if forward_reply else None)}
<filter version="{V}"><elements/></filter>
<transportName>TCP Sender</transportName><mode>DESTINATION</mode><enabled>true</enabled><waitForPrevious>false</waitForPrevious></connector>"""


def channel(cid: str, name: str, description: str, source: str, destinations: list[str]) -> str:
    pruning = f"<pruningSettings><pruneMetaDataDays>{PRUNE_DAYS}</pruneMetaDataDays><pruneContentDays>{PRUNE_DAYS}</pruneContentDays><archiveEnabled>false</archiveEnabled></pruningSettings>"
    return f"""<channel version="{V}"><id>{cid}</id><nextMetaDataId>{len(destinations) + 1}</nextMetaDataId><name>{name}</name><description>{escape(description)}</description><revision>1</revision>
{source}
<destinationConnectors>
{chr(10).join(destinations)}
</destinationConnectors>
<preprocessingScript>return message;</preprocessingScript><postprocessingScript>return;</postprocessingScript><deployScript>return;</deployScript><undeployScript>return;</undeployScript>
<properties version="{V}"><clearGlobalChannelMap>true</clearGlobalChannelMap><messageStorageMode>PRODUCTION</messageStorageMode><encryptData>false</encryptData><removeContentOnCompletion>false</removeContentOnCompletion><removeOnlyFilteredOnCompletion>false</removeOnlyFilteredOnCompletion><removeAttachmentsOnCompletion>false</removeAttachmentsOnCompletion><initialState>STARTED</initialState><storeAttachments>false</storeAttachments><metaDataColumns/><attachmentProperties version="{V}"><type>None</type><properties/></attachmentProperties>{RESOURCES}</properties>
<exportData><metadata><enabled>true</enabled>{pruning}</metadata></exportData>
</channel>"""


def channels(*, copy_tries_first: bool = False, outcomes_waits: bool = False) -> dict[str, tuple[str, str]]:
    """The four channels.

    The two switches rebuild the first lab design, for measuring only (lab/engine/measure_ack_delay.py):
    `copy_tries_first` makes the source try the monitor copy itself, and `outcomes_waits` makes handing a
    reply to Outcomes wait until Outcomes has processed it."""
    monitor = lambda i: tcp_destination(i, "copy-to-monitor", MONITOR_HOST, MONITOR_PORT, try_first=copy_tries_first)  # noqa: E731
    names = {f"{ORDERS}:1": "to-ris", f"{ORDERS}:2": "copy-to-monitor", f"{RESULTS}:1": "to-facility-inbox", f"{RESULTS}:2": "copy-to-monitor",
             f"{OUTCOMES}:1": "copy-to-monitor", f"{STATS}:1": "copy-to-monitor"}
    names_js = "{" + ", ".join(f"'{k}': '{v}'" for k, v in names.items()) + "}"
    return {
        ORDERS: ("Orders", channel(ORDERS, "Orders", "Synthetic lab. Facility orders go to the RIS. A queued copy goes to the monitor in the background. The RIS's reply goes to the monitor through Outcomes.",
                                   tcp_source(6661), [tcp_destination(1, "to-ris", "ris", 6700, forward_reply=True), monitor(2)])),
        RESULTS: ("Results", channel(RESULTS, "Results", "Synthetic lab. Final reports go to the facility inbox. A queued copy goes to the monitor in the background. The inbox's reply goes to the monitor through Outcomes.",
                                     tcp_source(6662), [tcp_destination(1, "to-facility-inbox", "facility-inbox", 6701, forward_reply=True), monitor(2)])),
        OUTCOMES: ("Outcomes", channel(OUTCOMES, "Outcomes", "Synthetic lab. Carries each destination's own acknowledgment (AA, AE or AR) to the monitor.",
                                       channel_reader_source(wait=outcomes_waits), [monitor(1)])),
        STATS: ("Stats", channel(STATS, "Stats", "Synthetic lab. Every real minute it sends the engine's own message counts, errors and queue sizes to the monitor. The monitor needs no login on the engine.",
                                 js_reader_source(STATS_SCRIPT.replace("__NAMES__", names_js), STATS_EVERY_MS), [monitor(1)])),
    }


def channels_without_monitor_parts() -> dict[str, tuple[str, str]]:
    """Orders and Results as a client would run them without us: one destination each, no copy to the
    monitor, no reply forwarded, and no Outcomes or Stats channel. For lab/driver/engine_growth.py only:
    it measures the engine's memory with and without our parts. Never saved as exports."""
    return {
        ORDERS: ("Orders", channel(ORDERS, "Orders", "Synthetic lab. Facility orders go to the RIS. No monitor parts: measuring only.",
                                   tcp_source(6661), [tcp_destination(1, "to-ris", "ris", 6700)])),
        RESULTS: ("Results", channel(RESULTS, "Results", "Synthetic lab. Final reports go to the facility inbox. No monitor parts: measuring only.",
                                     tcp_source(6662), [tcp_destination(1, "to-facility-inbox", "facility-inbox", 6701)])),
    }


# Lab mode "block". These lines go after the forward step of a destination's reply. The reply has
# already gone to the monitor. By itself the engine ends a rejected message as an error and goes on.
# Setting the status to QUEUED here keeps it at the head of the destination's queue, where the engine
# sends it again after the retry interval, for as long as the destination rejects it.
BLOCK = """
// Lab mode "block": a rejection (AE or AR) keeps the message queued. It is sent again, in order, with no limit.
if (reply != null && (String(reply).indexOf('MSA|AE') >= 0 || String(reply).indexOf('MSA|AR') >= 0)) {
    responseStatus = QUEUED;
    responseStatusMessage = 'Rejected by the destination. Lab mode: block.';
}"""
REJECT_CHANNELS = (ORDERS, RESULTS)   # the channels whose destination can reject a message


def with_reject_mode(chans: dict[str, tuple[str, str]], mode: str) -> dict[str, tuple[str, str]]:
    """The channels for a lab mode. "move-on" is the exports as saved. "block" adds BLOCK to each forward step."""
    if mode not in ON_REJECT:
        raise SystemExit(f"--on-reject is one of {', '.join(ON_REJECT)}; not {mode!r}")
    out = dict(chans)
    for cid in REJECT_CHANNELS:
        name, xml = chans[cid]
        if "responseStatus" in xml:
            raise SystemExit(f"the export of channel {name} already sets a reply status; the saved exports must be the engine's own behaviour")
        if mode == "move-on":
            continue
        edits, pieces, at = 0, [], 0
        while True:
            start = xml.find("<script>", at)
            if start < 0:
                break
            end = xml.index("</script>", start)
            pieces.append(xml[at:end])
            if "router.routeMessageByChannelId" in unescape(xml[start:end], {"&apos;": "'", "&quot;": '"'}):
                pieces.append(escape(BLOCK))
                edits += 1
            at = end
        pieces.append(xml[at:])
        if edits != 1:
            raise SystemExit(f"channel {name}: expected one forward step to edit for the block mode, found {edits}")
        out[cid] = (name, "".join(pieces))
    return out


def shape(xml: str) -> dict:
    """What a channel export says the channel is: its name, its source, and its destinations in order."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        return {"error": f"not XML: {e}"}
    return {"tag": root.tag, "id": root.findtext("id"), "name": root.findtext("name"), "source": root.findtext("sourceConnector/transportName"),
            "destinations": [(c.findtext("name"), c.findtext("transportName"), c.findtext("enabled")) for c in root.findall("destinationConnectors/connector")]}


def import_problems(sent_xml: str, stored_xml: str) -> list[str]:
    """Compare what the engine stored with what was sent. An empty list means the import took."""
    sent, got = shape(sent_xml), shape(stored_xml)
    if "error" in sent or sent.get("tag") != "channel" or not sent.get("source") or not sent.get("destinations"):
        return [f"the file sent is not a whole channel export: {sent}"]
    if "error" in got:
        return [f"the engine's stored channel is {got['error']}"]
    problems = []
    for key, label in (("tag", "kind of object"), ("id", "ID"), ("name", "name"), ("source", "source"), ("destinations", "destinations")):
        if got.get(key) != sent[key]:
            problems.append(f"{label}: sent {sent[key]!r}, the engine stored {got.get(key)!r}")
    return problems


def saved_channels(folder: Path | None = None) -> dict[str, tuple[str, str]]:
    """The committed exports in lab/engine/channels/, or the exports in `folder`. One set of files for every engine."""
    out = {}
    for cid, stem in CHANNEL_FILES.items():
        path = (folder or OUT) / f"{stem}.xml"
        if not path.exists():
            raise SystemExit(f"no saved export {path}; run configure.py --generate")
        text = path.read_text(encoding="utf-8")
        if f"<id>{cid}</id>" not in text:
            raise SystemExit(f"{path} is not the export of channel {cid}")
        out[cid] = (stem.capitalize(), text)
    return out


# ---------------------------------------------------------------- the API


class Engine:
    def __init__(self) -> None:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)  # the engine's own self-signed certificate, on 127.0.0.1
        self.s = requests.Session()
        self.s.verify = False
        self.s.headers["X-Requested-With"] = "OpenAPI"

    def wait(self, seconds: int = 240) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                if self.s.get(f"{API}/server/version", timeout=3).status_code in (200, 401):
                    return
            except requests.RequestException:
                pass
            time.sleep(2)
        raise SystemExit("the engine API did not answer on 127.0.0.1:8443")

    def login(self, user: str, password: str) -> bool:
        r = self.s.post(f"{API}/users/_login", data={"username": user, "password": password}, timeout=20)
        return r.status_code == 200 and "SUCCESS" in r.text

    def version(self) -> str:
        r = self.s.get(f"{API}/server/version", headers={"Accept": "text/plain"}, timeout=10)
        r.raise_for_status()
        return r.text.strip()

    def secure_admin(self, password: str) -> str:
        """Leave the engine with the generated admin password and no default login."""
        if self.login("admin", "admin"):
            r = self.s.put(f"{API}/users/1/password", data=password, headers={"Content-Type": "text/plain"}, timeout=10)
            if r.status_code not in (200, 204):
                raise SystemExit(f"could not change the admin password: HTTP {r.status_code}")
            changed = "the default login worked, and was changed"
        else:
            changed = "the default login did not work"
        fresh = Engine()
        if fresh.login("admin", "admin"):
            raise SystemExit("the default admin login still works; stopped")
        if not self.login("admin", password):
            raise SystemExit("the admin password in lab/.env does not work")
        return changed

    def put_channel(self, cid: str, xml: str) -> None:
        h = {"Content-Type": "application/xml"}
        exists = self.s.get(f"{API}/channels/{cid}", timeout=10).status_code == 200
        r = self.s.put(f"{API}/channels/{cid}?override=true", data=xml.encode(), headers=h, timeout=30) if exists else self.s.post(f"{API}/channels", data=xml.encode(), headers=h, timeout=30)
        if r.status_code not in (200, 201, 204) or "false" in r.text:
            raise SystemExit(f"the engine refused channel {cid}: HTTP {r.status_code} {r.text[:400]}")

    def deploy(self, ids: list[str]) -> None:
        body = "<set>" + "".join(f"<string>{i}</string>" for i in ids) + "</set>"
        r = self.s.post(f"{API}/channels/_deploy?returnErrors=true", data=body, headers={"Content-Type": "application/xml"}, timeout=120)
        if r.status_code not in (200, 204):
            raise SystemExit(f"deploy failed: HTTP {r.status_code} {r.text[:600]}")

    def statuses(self) -> dict[str, dict]:
        """Per channel: its state, and per connector the counts sent, queued and errored."""
        r = self.s.get(f"{API}/channels/statuses", headers={"Accept": "application/xml"}, timeout=15)
        r.raise_for_status()
        out: dict[str, dict] = {}
        for st in ET.fromstring(r.text).findall("dashboardStatus"):
            def stats(node) -> dict:
                d = {e[0].text: int(e[1].text) for e in node.findall("statistics/entry")}
                d["QUEUED_NOW"] = int(node.findtext("queued") or 0)
                d["META_ID"] = int(node.findtext("metaDataId") or 0)
                d["STATE"] = node.findtext("state")
                return d
            out[st.findtext("channelId")] = {
                "name": st.findtext("name"), "state": st.findtext("state"), "stats": stats(st),
                "connectors": {c.findtext("name"): stats(c) for c in st.findall("childStatuses/dashboardStatus")},
            }
        return out

    def clear_statistics(self) -> None:
        r = self.s.post(f"{API}/channels/_clearAllStatistics", timeout=30)
        if r.status_code not in (200, 204):
            raise RuntimeError(f"could not clear the engine's counts: HTTP {r.status_code}")

    def export(self, cid: str) -> str:
        r = self.s.get(f"{API}/channels/{cid}", headers={"Accept": "application/xml"}, timeout=15)
        r.raise_for_status()
        return r.text

    # ---- the data pruner

    def pruner_properties(self) -> dict[str, str]:
        r = self.s.get(f"{API}/extensions/Data%20Pruner/properties", headers={"Accept": "application/xml"}, timeout=15)
        r.raise_for_status()
        return {p.get("name"): p.text or "" for p in ET.fromstring(r.text).findall("property")}

    def enable_pruner(self) -> dict[str, str]:
        """Turn the data pruner on. It runs on its own schedule, every hour. Each channel keeps messages for PRUNE_DAYS."""
        props = self.pruner_properties()
        props["enabled"] = "true"
        props["archiveEnabled"] = "false"
        props.setdefault("pruningBlockSize", "1000")
        body = "<properties>" + "".join(f'<property name="{escape(k)}">{escape(v)}</property>' for k, v in props.items()) + "</properties>"
        r = self.s.put(f"{API}/extensions/Data%20Pruner/properties", data=body.encode(), headers={"Content-Type": "application/xml"}, timeout=30)
        if r.status_code not in (200, 204):
            raise SystemExit(f"could not turn the data pruner on: HTTP {r.status_code} {r.text[:300]}")
        return self.pruner_properties()

    def start_pruner(self) -> None:
        r = self.s.post(f"{API}/extensions/datapruner/_start", timeout=30)
        if r.status_code not in (200, 204):
            raise RuntimeError(f"could not start the data pruner: HTTP {r.status_code} {r.text[:300]}")

    def pruner_status(self) -> dict[str, str]:
        r = self.s.get(f"{API}/extensions/datapruner/status", headers={"Accept": "application/xml"}, timeout=15)
        r.raise_for_status()
        return {e[0].text: (e[1].text or "") for e in ET.fromstring(r.text).findall("entry")}


def connect() -> Engine:
    e = Engine()
    e.wait()
    if not e.login("admin", env()["OIE_ADMIN_PASSWORD"]):
        raise SystemExit("could not log in to the engine with the password in lab/.env; run lab\\up.ps1")
    return e


def not_started(st: dict, chans: dict[str, tuple[str, str]]) -> list[str]:
    """Every channel that is not deployed and started, and every destination that is not started. Empty means all are."""
    out = []
    for cid, (name, xml) in chans.items():
        ch = st.get(cid)
        if ch is None:
            out.append(f"channel {name}: not deployed")
            continue
        if ch["state"] != "STARTED":
            out.append(f"channel {name}: {ch['state']}")
        for dest, _transport, enabled in shape(xml).get("destinations", []):
            state = ch["connectors"].get(dest, {}).get("STATE", "missing")
            if enabled == "true" and state != "STARTED":
                out.append(f"channel {name}, destination {dest}: {state}")
    return out


def load(e: Engine, chans: dict[str, tuple[str, str]]) -> None:
    """Import the channels, read each one back, deploy, and confirm each is deployed and started."""
    for cid, (name, xml) in chans.items():
        e.put_channel(cid, xml)
        # The engine's answer to the import is not trusted. Read the channel back and compare it.
        try:
            stored = e.export(cid)
        except requests.RequestException as err:
            raise SystemExit(f"channel {name}: the import was answered, but the channel cannot be read back: {err}")
        problems = import_problems(xml, stored)
        if problems:
            raise SystemExit(f"channel {name}: the engine answered the import but did not store the channel as sent. " + "; ".join(problems))
    e.deploy(list(chans))
    end = time.monotonic() + 90
    waiting = ["not checked"]
    while time.monotonic() < end:
        waiting = not_started(e.statuses(), chans)
        if not waiting:
            return
        time.sleep(1)
    raise SystemExit("after the deploy, not everything is deployed and started: " + "; ".join(waiting))


def stable_export(text: str) -> str:
    """An export without the lines that change on every save."""
    return "\n".join(line for line in text.splitlines() if "<time>" not in line and "<timezone>" not in line) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--generate", action="store_true", help="build the channels from the templates and save the exports")
    ap.add_argument("--channels-from", type=Path, help="load the channel exports in this folder, not the committed ones")
    ap.add_argument("--export-to", type=Path, help="after loading, save this engine's own exports of the channels to this folder")
    ap.add_argument("--without-monitor-parts", action="store_true", help="measuring only: load Orders and Results with no copy to the monitor, and no Outcomes or Stats channel")
    ap.add_argument("--on-reject", choices=ON_REJECT, default=DEFAULT_ON_REJECT, help="what the engine does with a message its destination rejects (lab mode)")
    a = ap.parse_args()
    if a.on_reject != DEFAULT_ON_REJECT and (a.generate or a.export_to):
        raise SystemExit("exports are saved in the move-on mode only (the engine's own behaviour); leave --on-reject off")
    name = active_engine()
    e = Engine()
    e.wait()
    print(f"engine: {ENGINES[name]['label']} ({ENGINES[name]['role']}); the API reports version {e.version()}")
    print("engine admin password:", e.secure_admin(env()["OIE_ADMIN_PASSWORD"]))
    if a.without_monitor_parts:
        if a.generate or a.export_to or a.channels_from or a.on_reject != DEFAULT_ON_REJECT:
            raise SystemExit("--without-monitor-parts is for the engine growth test only; it takes no other channel option")
        if e.statuses():
            raise SystemExit("--without-monitor-parts needs an engine with no channels: run lab\\down.ps1 -Wipe first")
        chans = channels_without_monitor_parts()
    else:
        chans = with_reject_mode(channels() if a.generate else saved_channels(a.channels_from), a.on_reject)
    load(e, chans)
    PARTS_FILE.write_text("without" if a.without_monitor_parts else "with", encoding="utf-8")
    REJECT_FILE.write_text(a.on_reject, encoding="utf-8")
    props = e.enable_pruner()
    print(f"data pruner: enabled={props.get('enabled')}; each channel keeps messages for {PRUNE_DAYS} day")
    if a.generate:
        OUT.mkdir(parents=True, exist_ok=True)
        for cid, stem in CHANNEL_FILES.items():
            (OUT / f"{stem}.xml").write_text(stable_export(e.export(cid)), encoding="utf-8", newline="\n")
        print(f"saved {len(CHANNEL_FILES)} channel exports from {ENGINES[name]['label']} to lab/engine/channels/")
    if a.export_to:
        a.export_to.mkdir(parents=True, exist_ok=True)
        for cid, stem in CHANNEL_FILES.items():
            (a.export_to / f"{stem}.xml").write_text(stable_export(e.export(cid)), encoding="utf-8", newline="\n")
        print(f"saved {len(CHANNEL_FILES)} channel exports from {ENGINES[name]['label']} to {a.export_to}")
    st = e.statuses()
    for cid, (cname, _) in chans.items():
        dests = ", ".join(f"{d} {s['STATE']}" for d, s in st[cid]["connectors"].items())
        print(f"channel {cname}: imported and read back, deployed, {st[cid]['state']} ({dests})")
    print(f"a rejected message: lab mode {a.on_reject!r}")


def set_reject_mode(e: Engine, mode: str) -> None:
    """Switch the lab mode on the running engine: load the saved exports for that mode and deploy them."""
    load(e, with_reject_mode(saved_channels(), mode))
    REJECT_FILE.write_text(mode, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())

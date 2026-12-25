"""The made-up client's engine channels. Synthetic lab. Not a client system.

The client is a made-up mobile x-ray company. Two made-up nursing homes send it
orders: HOMEB in HL7 2.5.1 (and 2.3 from an old system), HOMED in HL7 2.8. Reports
go back to both.

Unlike the lab's own four channels, these channels rebuild each message for the
next system. A mapping step reads the patient, the exam, the side, the reason, the
priority and the time, and writes them again in the next system's layout.

    Orders    homes -> the company's schedule          (listens on 6661)
    Reports   the company's reports -> both homes      (listens on 6662)
    Notices   a refusal by the next system -> the support desk

The channel XML and every script here are written for this lab, from the engine's
public documentation and from exports of the running engine. No code is copied
from the engine or from any company.

`SETTINGS` is how the client's channels are set when they are right. Each key is
one thing a person sets in the engine. `build(settings)` writes the channels for
any values.
"""
from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path
from xml.sax.saxutils import escape

LAB = Path(__file__).resolve().parents[2]
if str(LAB / "engine") not in sys.path:
    sys.path.insert(0, str(LAB / "engine"))

import configure as lab_engine  # noqa: E402  (lab/engine/configure.py; read, never changed)

V = lab_engine.V   # the version label on the channel XML: the oldest engine the lab tests
ORDERS, REPORTS, NOTICES = (str(uuid.uuid5(uuid.NAMESPACE_URL, f"settings-check/{n}")) for n in ("orders", "reports", "notices"))
ENDPOINTS = "endpoints"   # the container that plays the schedule, the two homes and the support desk
PORTS = {"schedule": 6700, "homeb": 6711, "homed": 6712, "support": 6720}
RETRY_MS = 1000

# The company's own exam list: code -> its label, in our own words. The mapping step writes the label again from the code.
EXAMS = {
    "73110": "wrist x-ray, 3 views",
    "73030": "shoulder x-ray, 2 views",
    "73562": "knee x-ray, 3 views",
    "73630": "foot x-ray, 3 views",
    "71046": "chest x-ray, 2 views",
    "72100": "lower spine x-ray, 2 views",
}

SETTINGS = {
    # Where the mapping step looks for an order's priority, in this order. The first place with a value wins.
    "priority_places": ["TQ1-9", "ORC-7.6"],
    # A time with no zone is read in the home's zone, by name. A fixed offset here (such as "-0500") is used instead, all year.
    "home_zone": "America/New_York",
    "no_zone_offset": None,
    # The exam label is written again from the company's list, with the side in front.
    "keep_side": True,
    # Also write a copy of the priority into a note segment.
    "priority_note": False,
    # What happens when the next system refuses a message. "tell": the engine ends it as an error, goes on, and tells
    # the support desk. "silent": it ends as an error and nobody is told. "resend": it is sent again every second, with no limit.
    "order_refused": "tell",
    "report_refused": "tell",
    # Which report statuses go on to the homes: final and corrected.
    "report_statuses": ["F", "C"],
    # How many days the engine keeps a stored message. The data pruner deletes older ones.
    "keep_days": 30,
    "pruner_on": True,
    # A channel named here keeps its own number of days. None means for ever.
    "keep_days_for": {},
    # Other channels on the engine: {"name", "description", "port", "enabled", "kind"}. Kind "mllp" (the default) listens on its
    # port and passes messages to the schedule. Kind "http" listens for web requests on its port and does nothing with them.
    "extra_channels": [],
    # Changes to a script's text, for a setting that has no key here: {"ORDER_MAPPING" | "REPORT_MAPPING" | "TELL" | "HELPERS": [[old, new], ...]}.
    # "TELL:to-schedule", "TELL:to-home-b" and "TELL:to-home-d" change the reply step of that one destination only.
    "script_edits": {},
}

HELPERS = r"""
function txt(v) { return v == null ? '' : String(v.toString()); }
function two(n) { return (n < 10 ? '0' : '') + n; }
function nowUtc() {
    var d = new Date();
    return '' + d.getUTCFullYear() + two(d.getUTCMonth() + 1) + two(d.getUTCDate()) + two(d.getUTCHours()) + two(d.getUTCMinutes()) + two(d.getUTCSeconds()) + '+0000';
}
function pipes(n) { var s = ''; for (var i = 0; i < n; i++) { s += '|'; } return s; }
// A time with an offset stays as it is. A time with none gets the offset the home's zone has on that day.
function withZone(raw) {
    var m = /^(\d{12}|\d{14})([+-]\d{4})?$/.exec(raw);
    if (!m || m[2]) { return raw; }
    var digits = m[1].length == 12 ? m[1] + '00' : m[1];
    if (S.no_zone_offset) { return digits + S.no_zone_offset; }
    var local = java.time.LocalDateTime.parse(digits, java.time.format.DateTimeFormatter.ofPattern('yyyyMMddHHmmss'));
    var offset = String(local.atZone(java.time.ZoneId.of(S.home_zone)).getOffset().getId());
    return digits + (offset == 'Z' ? '+0000' : offset.replace(':', ''));
}
// The exam label is written again from the company's own list. The side goes in front, as a word.
function examLabel(code, label) {
    var side = /\s(LT|RT)$/.exec(label);
    var body = EXAMS[code] ? EXAMS[code] : label.replace(/\s(LT|RT)$/, '');
    var word = side && S.keep_side ? (side[1] == 'LT' ? 'Left ' : 'Right ') : '';
    var whole = word + body;
    return whole.charAt(0).toUpperCase() + whole.substring(1);
}
"""

ORDER_MAPPING = r"""// Orders: read the order, and write it again in the schedule's layout.
var S = __SETTINGS__;
var EXAMS = __EXAMS__;
__HELPERS__
var PLACES = {
    'TQ1-9': function () { return txt(msg['TQ1']['TQ1.9']['TQ1.9.1']); },
    'ORC-7.6': function () { return txt(msg['ORC']['ORC.7']['ORC.7.6']); }
};
var control = txt(msg['MSH']['MSH.10']['MSH.10.1']);
var home = txt(msg['MSH']['MSH.4']['MSH.4.1']);
var patient = txt(msg['PID']['PID.3']['PID.3.1']);
var name = txt(msg['PID']['PID.5']['PID.5.1']) + '^' + txt(msg['PID']['PID.5']['PID.5.2']);
var born = txt(msg['PID']['PID.7']['PID.7.1']);
var sex = txt(msg['PID']['PID.8']['PID.8.1']);
var order = txt(msg['ORC']['ORC.2']['ORC.2.1']);
var when = withZone(txt(msg['ORC']['ORC.9']['ORC.9.1']));
var code = txt(msg['OBR']['OBR.4']['OBR.4.1']);
var label = examLabel(code, txt(msg['OBR']['OBR.4']['OBR.4.2']));
var reason = txt(msg['OBR']['OBR.31']['OBR.31.2']);
var priority = '';
for (var i = 0; i < S.priority_places.length && priority == ''; i++) {
    priority = PLACES[S.priority_places[i]]();
}
var out = [
    'MSH|^~\\&|ENGINE|XRAYCO|SCHEDULE|XRAYCO|' + nowUtc() + '||ORM^O01|' + control + '|P|2.5.1',
    'PID|1||' + patient + '^^^' + home + '^MR||' + name + '||' + born + '|' + sex,
    'ORC|NW|' + order + '^' + home + '|||||^^^^^' + priority + '||' + when,
    'OBR|1|' + order + '^' + home + '||' + code + '^' + label + '^C4' + pipes(27) + '^' + reason
];
if (S.priority_note) { out.push('NTE|1||Priority copy: ' + priority); }
channelMap.put('out', out.join('\r'));
"""

REPORT_MAPPING = r"""// Reports: read the report, and write it again in the homes' layout. Each report goes to its own home only.
var S = __SETTINGS__;
var EXAMS = __EXAMS__;
__HELPERS__
var DESTINATION = {'HOMEB': 'to-home-b', 'HOMED': 'to-home-d'};
var control = txt(msg['MSH']['MSH.10']['MSH.10.1']);
var home = txt(msg['MSH']['MSH.6']['MSH.6.1']);
var status = txt(msg['OBR']['OBR.25']['OBR.25.1']);
if (S.report_statuses.indexOf(status) < 0 || !DESTINATION[home]) {
    destinationSet.removeAll();
} else {
    destinationSet.removeAllExcept(DESTINATION[home]);
    var patient = txt(msg['PID']['PID.3']['PID.3.1']);
    var name = txt(msg['PID']['PID.5']['PID.5.1']) + '^' + txt(msg['PID']['PID.5']['PID.5.2']);
    var born = txt(msg['PID']['PID.7']['PID.7.1']);
    var sex = txt(msg['PID']['PID.8']['PID.8.1']);
    var order = txt(msg['OBR']['OBR.2']['OBR.2.1']);
    var filler = txt(msg['OBR']['OBR.3']['OBR.3.1']);
    var code = txt(msg['OBR']['OBR.4']['OBR.4.1']);
    var label = examLabel(code, txt(msg['OBR']['OBR.4']['OBR.4.2']));
    var examined = withZone(txt(msg['OBR']['OBR.7']['OBR.7.1']));
    var reported = withZone(txt(msg['OBR']['OBR.22']['OBR.22.1']));
    var text = txt(msg['OBX']['OBX.5']['OBX.5.1']);
    var out = [
        'MSH|^~\\&|ENGINE|XRAYCO|EHR|' + home + '|' + nowUtc() + '||ORU^R01|' + control + '|P|2.5.1',
        'PID|1||' + patient + '^^^' + home + '^MR||' + name + '||' + born + '|' + sex,
        'OBR|1|' + order + '^' + home + '|' + filler + '^XRAYCO|' + code + '^' + label + '^C4|||' + examined + pipes(15) + reported + '|||' + status,
        'OBX|1|TX|REPORT^Report text||' + text + '||||||' + status
    ];
    channelMap.put('out', out.join('\r'));
}
"""

# The reply step of a destination. When the next system refuses a message (AE or AR), the engine ends the
# message as an error and goes on. This step tells the support desk, with IDs only.
TELL = r"""// A refusal by the next system: tell the support desk. The notice carries IDs only.
function two(n) { return (n < 10 ? '0' : '') + n; }
var reply = response.getMessage();
var refused = reply == null ? null : /MSA\|(AE|AR)\|([^|\r\n]*)/.exec(String(reply));
if (refused) {
    var d = new Date();
    var stamp = '' + d.getUTCFullYear() + two(d.getUTCMonth() + 1) + two(d.getUTCDate()) + two(d.getUTCHours()) + two(d.getUTCMinutes()) + two(d.getUTCSeconds()) + '+0000';
    router.routeMessageByChannelId('__NOTICES__', 'MSH|^~\\&|ENGINE|XRAYCO|SUPPORT|XRAYCO|' + stamp + '||ZNT^Z01|N' + refused[2] + '|P|2.5.1\rZNT|1|' + refused[2] + '|__WHAT__|' + refused[1]);
}
"""

# The other way to set the reply step: a refused message stays at the head of the queue and is sent again.
RESEND = r"""// A refusal by the next system: keep the message queued. It is sent again, in order, with no limit.
var reply = response.getMessage();
if (reply != null && /MSA\|(AE|AR)\|/.test(String(reply))) {
    responseStatus = QUEUED;
    responseStatusMessage = 'Refused by the next system. It will be sent again.';
}
"""

TEMPLATES = {"ORDER_MAPPING": ORDER_MAPPING, "REPORT_MAPPING": REPORT_MAPPING, "TELL": TELL, "RESEND": RESEND, "HELPERS": HELPERS}


def script(which: str, settings: dict, edits: dict | None = None, where: str = "", **words: str) -> str:
    """Fill a script's placeholders. The settings go in as a JSON value the script reads."""
    def text(name: str) -> str:
        t = TEMPLATES[name]
        for old, new in [*(edits or {}).get(name, []), *((edits or {}).get(f"{name}:{where}", []) if where else [])]:
            if t.count(old) != 1:
                raise ValueError(f"script edit for {name}: the text to replace is there {t.count(old)} times, not once: {old!r}")
            t = t.replace(old, new)
        return t
    out = text(which).replace("__HELPERS__", text("HELPERS")).replace("__SETTINGS__", json.dumps(settings, sort_keys=True)).replace("__EXAMS__", json.dumps(EXAMS, sort_keys=True))
    out = out.replace("__NOTICES__", NOTICES)
    for key, value in words.items():
        out = out.replace(f"__{key}__", value)
    return out


def _transformer(tag: str, steps: list[tuple[str, str]] | None = None) -> str:
    body = "".join(
        f"""<com.mirth.connect.plugins.javascriptstep.JavaScriptStep version="{V}"><name>{escape(name)}</name><sequenceNumber>{i}</sequenceNumber><enabled>true</enabled><script>{escape(text)}</script></com.mirth.connect.plugins.javascriptstep.JavaScriptStep>"""
        for i, (name, text) in enumerate(steps or []))
    return f"""<{tag} version="{V}"><elements>{body}</elements><inboundDataType>HL7V2</inboundDataType><outboundDataType>HL7V2</outboundDataType>
{lab_engine._datatype("inboundProperties")}
{lab_engine._datatype("outboundProperties")}
</{tag}>"""


def listener(port: int, steps: list[tuple[str, str]] | None = None) -> str:
    """A TCP listener (MLLP) with the mapping step on it."""
    return f"""<sourceConnector version="{V}"><metaDataId>0</metaDataId><name>sourceConnector</name>
<properties class="com.mirth.connect.connectors.tcp.TcpReceiverProperties" version="{V}"><pluginProperties/>
<listenerConnectorProperties version="{V}"><host>0.0.0.0</host><port>{port}</port></listenerConnectorProperties>
{lab_engine._source_props()}
{lab_engine.MLLP}
<serverMode>true</serverMode><remoteAddress></remoteAddress><remotePort></remotePort><overrideLocalBinding>false</overrideLocalBinding><reconnectInterval>5000</reconnectInterval><receiveTimeout>0</receiveTimeout><bufferSize>65536</bufferSize><maxConnections>20</maxConnections><keepConnectionOpen>true</keepConnectionOpen><dataTypeBinary>false</dataTypeBinary><charsetEncoding>UTF-8</charsetEncoding><respondOnNewConnection>0</respondOnNewConnection><responseAddress></responseAddress><responsePort></responsePort>
</properties>
{_transformer("transformer", steps)}
<filter version="{V}"><elements/></filter>
<transportName>TCP Listener</transportName><mode>SOURCE</mode><enabled>true</enabled><waitForPrevious>true</waitForPrevious></sourceConnector>"""


def http_listener(port: int, path: str) -> str:
    """A listener for web requests. Nothing in the made-up client sends to one."""
    return f"""<sourceConnector version="{V}"><metaDataId>0</metaDataId><name>sourceConnector</name>
<properties class="com.mirth.connect.connectors.http.HttpReceiverProperties" version="{V}"><pluginProperties/>
<listenerConnectorProperties version="{V}"><host>0.0.0.0</host><port>{port}</port></listenerConnectorProperties>
{lab_engine._source_props()}
<xmlBody>false</xmlBody><parseMultipart>true</parseMultipart><includeMetadata>false</includeMetadata><binaryMimeTypes>application/.*(?&lt;!json|xml)$|image/.*|video/.*|audio/.*</binaryMimeTypes><binaryMimeTypesRegex>true</binaryMimeTypesRegex><responseContentType>text/plain</responseContentType><responseDataTypeBinary>false</responseDataTypeBinary><responseStatusCode></responseStatusCode><responseHeaders class="linked-hash-map"/><responseHeadersVariable></responseHeadersVariable><useResponseHeadersVariable>false</useResponseHeadersVariable><charset>UTF-8</charset><contextPath>{escape(path)}</contextPath><timeout>30000</timeout><staticResources/>
</properties>
{_transformer("transformer")}
<filter version="{V}"><elements/></filter>
<transportName>HTTP Listener</transportName><mode>SOURCE</mode><enabled>true</enabled><waitForPrevious>true</waitForPrevious></sourceConnector>"""


def do_nothing(meta_id: int, name: str) -> str:
    """A destination that runs an empty script."""
    return f"""<connector version="{V}"><metaDataId>{meta_id}</metaDataId><name>{name}</name>
<properties class="com.mirth.connect.connectors.js.JavaScriptDispatcherProperties" version="{V}"><pluginProperties/>
<destinationConnectorProperties version="{V}"><queueEnabled>false</queueEnabled><sendFirst>false</sendFirst><retryIntervalMillis>10000</retryIntervalMillis><regenerateTemplate>false</regenerateTemplate><retryCount>0</retryCount><rotate>false</rotate><includeFilterTransformer>false</includeFilterTransformer><threadCount>1</threadCount><threadAssignmentVariable></threadAssignmentVariable><validateResponse>false</validateResponse>{lab_engine.RESOURCES}<queueBufferSize>1000</queueBufferSize><reattachAttachments>true</reattachAttachments></destinationConnectorProperties>
<script>return;</script>
</properties>
{_transformer("transformer")}
{_transformer("responseTransformer")}
<filter version="{V}"><elements/></filter>
<transportName>JavaScript Writer</transportName><mode>DESTINATION</mode><enabled>true</enabled><waitForPrevious>true</waitForPrevious></connector>"""


def sender(meta_id: int, name: str, port: int, *, template: str, reply_steps: list[tuple[str, str]] | None = None) -> str:
    """A TCP sender (MLLP) with a queue. It tries the send first. A link that is down queues the message."""
    return f"""<connector version="{V}"><metaDataId>{meta_id}</metaDataId><name>{name}</name>
<properties class="com.mirth.connect.connectors.tcp.TcpDispatcherProperties" version="{V}"><pluginProperties/>
<destinationConnectorProperties version="{V}"><queueEnabled>true</queueEnabled><sendFirst>true</sendFirst><retryIntervalMillis>{RETRY_MS}</retryIntervalMillis><regenerateTemplate>false</regenerateTemplate><retryCount>0</retryCount><rotate>false</rotate><includeFilterTransformer>false</includeFilterTransformer><threadCount>1</threadCount><threadAssignmentVariable></threadAssignmentVariable><validateResponse>true</validateResponse>{lab_engine.RESOURCES}<queueBufferSize>1000</queueBufferSize><reattachAttachments>true</reattachAttachments></destinationConnectorProperties>
{lab_engine.MLLP}
<serverMode>false</serverMode><remoteAddress>{ENDPOINTS}</remoteAddress><remotePort>{port}</remotePort><overrideLocalBinding>false</overrideLocalBinding><localAddress>0.0.0.0</localAddress><localPort>0</localPort><sendTimeout>5000</sendTimeout><bufferSize>65536</bufferSize><maxConnections>10</maxConnections><keepConnectionOpen>false</keepConnectionOpen><checkRemoteHost>false</checkRemoteHost><responseTimeout>5000</responseTimeout><ignoreResponse>false</ignoreResponse><queueOnResponseTimeout>true</queueOnResponseTimeout><dataTypeBinary>false</dataTypeBinary><charsetEncoding>UTF-8</charsetEncoding><template>{escape(template)}</template>
</properties>
{_transformer("transformer")}
{_transformer("responseTransformer", reply_steps)}
<filter version="{V}"><elements/></filter>
<transportName>TCP Sender</transportName><mode>DESTINATION</mode><enabled>true</enabled><waitForPrevious>true</waitForPrevious></connector>"""


def channel(cid: str, name: str, description: str, source: str, destinations: list[str], *, keep_days: int | None, enabled: bool = True) -> str:
    """One channel. `keep_days` None means the channel keeps its stored messages for ever."""
    days = "" if keep_days is None else f"<pruneMetaDataDays>{keep_days}</pruneMetaDataDays><pruneContentDays>{keep_days}</pruneContentDays>"
    return f"""<channel version="{V}"><id>{cid}</id><nextMetaDataId>{len(destinations) + 1}</nextMetaDataId><name>{escape(name)}</name><description>{escape(description)}</description><revision>1</revision>
{source}
<destinationConnectors>
{chr(10).join(destinations)}
</destinationConnectors>
<preprocessingScript>return message;</preprocessingScript><postprocessingScript>return;</postprocessingScript><deployScript>return;</deployScript><undeployScript>return;</undeployScript>
<properties version="{V}"><clearGlobalChannelMap>true</clearGlobalChannelMap><messageStorageMode>PRODUCTION</messageStorageMode><encryptData>false</encryptData><removeContentOnCompletion>false</removeContentOnCompletion><removeOnlyFilteredOnCompletion>false</removeOnlyFilteredOnCompletion><removeAttachmentsOnCompletion>false</removeAttachmentsOnCompletion><initialState>STARTED</initialState><storeAttachments>false</storeAttachments><metaDataColumns/><attachmentProperties version="{V}"><type>None</type><properties/></attachmentProperties>{lab_engine.RESOURCES}</properties>
<exportData><metadata><enabled>{str(enabled).lower()}</enabled><pruningSettings>{days}<archiveEnabled>false</archiveEnabled></pruningSettings></metadata></exportData>
</channel>"""


def build(settings: dict | None = None) -> dict[str, tuple[str, str]]:
    """The client's channels for these settings: channel ID -> (name, XML)."""
    s = {**SETTINGS, **(settings or {})}
    unknown = set(s) - set(SETTINGS)
    if unknown:
        raise ValueError(f"not a setting of the made-up client: {sorted(unknown)}")
    in_script = {k: s[k] for k in ("priority_places", "home_zone", "no_zone_offset", "keep_side", "priority_note", "report_statuses")}
    keep, edits = s["keep_days"], s["script_edits"]

    def reply_steps(mode: str, what: str, where: str) -> list[tuple[str, str]]:
        if mode == "tell":
            return [("tell the support desk about a refusal", script("TELL", in_script, edits, where, WHAT=what))]
        if mode == "resend":
            return [("send a refused message again", script("RESEND", in_script, edits))]
        if mode == "silent":
            return []
        raise ValueError(f"a refusal is handled as tell, silent or resend; not {mode!r}")

    tell_order = reply_steps(s["order_refused"], "order refused by the schedule", "to-schedule")
    tell_b = reply_steps(s["report_refused"], "report refused by the home", "to-home-b")
    tell_d = reply_steps(s["report_refused"], "report refused by the home", "to-home-d")
    days = lambda name: s["keep_days_for"].get(name, keep)  # noqa: E731
    extra = {}
    for x in s["extra_channels"]:
        cid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"settings-check/extra/{x['name']}"))
        if x.get("kind", "mllp") == "http":
            source, dests = http_listener(x["port"], x.get("path", "/")), [do_nothing(1, "do-nothing")]
        else:
            source, dests = listener(x["port"]), [sender(1, "to-schedule", PORTS["schedule"], template="${message.encodedData}")]
        extra[cid] = (x["name"], channel(cid, x["name"], x["description"], source, dests, keep_days=days(x["name"]), enabled=x.get("enabled", True)))
    return {**extra, **{
        ORDERS: ("Orders", channel(
            ORDERS, "Orders", "Synthetic lab. Orders from the two homes go to the company's schedule. The mapping step writes each order again in the schedule's layout.",
            listener(6661, [("write the order in the schedule's layout", script("ORDER_MAPPING", in_script, edits))]),
            [sender(1, "to-schedule", PORTS["schedule"], template="${out}", reply_steps=tell_order)], keep_days=days("Orders"))),
        REPORTS: ("Reports", channel(
            REPORTS, "Reports", "Synthetic lab. Final and corrected reports go back to the home that ordered the exam. The mapping step writes each report again in the homes' layout.",
            listener(6662, [("write the report in the homes' layout", script("REPORT_MAPPING", in_script, edits))]),
            [sender(1, "to-home-b", PORTS["homeb"], template="${out}", reply_steps=tell_b),
             sender(2, "to-home-d", PORTS["homed"], template="${out}", reply_steps=tell_d)], keep_days=days("Reports"))),
        NOTICES: ("Notices", channel(
            NOTICES, "Notices", "Synthetic lab. When the next system refuses a message, a short notice with IDs only goes to the support desk.",
            lab_engine.channel_reader_source(), [sender(1, "to-support-desk", PORTS["support"], template="${message.encodedData}")], keep_days=days("Notices"))),
    }}

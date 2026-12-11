"""Configure the lab's Open Integration Engine through its REST API.

    .venv/Scripts/python lab/engine/configure.py

It waits for the engine, replaces the default admin password with the one in
lab/.env, builds three channels, deploys them, and saves each channel's export
to lab/engine/channels/. The exports hold container names and ports. They hold
no secret. docs/lab/engine.md explains the design.

The channel XML below is written for this lab from the engine's public
documentation and from exports of the running engine.
"""
from __future__ import annotations

import sys
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

import requests
import urllib3

LAB = Path(__file__).resolve().parents[1]
API = "https://127.0.0.1:8443/api"
V = "4.5.2"
OUT = LAB / "engine" / "channels"

# Fixed IDs, so a second run updates the same channels.
ORDERS, RESULTS, OUTCOMES = (str(uuid.uuid5(uuid.NAMESPACE_URL, f"imaging-lab/{n}")) for n in ("orders", "results", "outcomes"))
MONITOR_HOST, MONITOR_PORT = "127.0.0.1", 6670  # the TLS sidecar, on the engine's own loopback
RETRY_MS = 1000


def env() -> dict[str, str]:
    out = {}
    for line in (LAB / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k] = v
    return out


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
SOURCE_PROPS = f"""<sourceConnectorProperties version="{V}"><responseVariable>Auto-generate (After source transformer)</responseVariable><respondAfterProcessing>true</respondAfterProcessing><processBatch>false</processBatch><firstResponse>false</firstResponse><processingThreads>1</processingThreads>{RESOURCES}<queueBufferSize>1000</queueBufferSize></sourceConnectorProperties>"""


def tcp_source(port: int) -> str:
    return f"""<sourceConnector version="{V}"><metaDataId>0</metaDataId><name>sourceConnector</name>
<properties class="com.mirth.connect.connectors.tcp.TcpReceiverProperties" version="{V}"><pluginProperties/>
<listenerConnectorProperties version="{V}"><host>0.0.0.0</host><port>{port}</port></listenerConnectorProperties>
{SOURCE_PROPS}
{MLLP}
<serverMode>true</serverMode><remoteAddress></remoteAddress><remotePort></remotePort><overrideLocalBinding>false</overrideLocalBinding><reconnectInterval>5000</reconnectInterval><receiveTimeout>0</receiveTimeout><bufferSize>65536</bufferSize><maxConnections>10</maxConnections><keepConnectionOpen>true</keepConnectionOpen><dataTypeBinary>false</dataTypeBinary><charsetEncoding>UTF-8</charsetEncoding><respondOnNewConnection>0</respondOnNewConnection><responseAddress></responseAddress><responsePort></responsePort>
</properties>
{_transformer("transformer")}
<filter version="{V}"><elements/></filter>
<transportName>TCP Listener</transportName><mode>SOURCE</mode><enabled>true</enabled><waitForPrevious>true</waitForPrevious></sourceConnector>"""


def channel_reader_source() -> str:
    return f"""<sourceConnector version="{V}"><metaDataId>0</metaDataId><name>sourceConnector</name>
<properties class="com.mirth.connect.connectors.vm.VmReceiverProperties" version="{V}"><pluginProperties/>
{SOURCE_PROPS.replace("Auto-generate (After source transformer)", "None")}
</properties>
{_transformer("transformer")}
<filter version="{V}"><elements/></filter>
<transportName>Channel Reader</transportName><mode>SOURCE</mode><enabled>true</enabled><waitForPrevious>true</waitForPrevious></sourceConnector>"""


# The destination's own acknowledgment goes to the monitor as it is, through the Outcomes channel.
FORWARD = f"""var reply = response.getMessage();
if (reply != null && String(reply).indexOf('MSA|') >= 0) {{
    router.routeMessageByChannelId('{OUTCOMES}', String(reply));
}}"""


def tcp_destination(meta_id: int, name: str, host: str, port: int, *, forward_reply: bool) -> str:
    return f"""<connector version="{V}"><metaDataId>{meta_id}</metaDataId><name>{name}</name>
<properties class="com.mirth.connect.connectors.tcp.TcpDispatcherProperties" version="{V}"><pluginProperties/>
<destinationConnectorProperties version="{V}"><queueEnabled>true</queueEnabled><sendFirst>true</sendFirst><retryIntervalMillis>{RETRY_MS}</retryIntervalMillis><regenerateTemplate>false</regenerateTemplate><retryCount>0</retryCount><rotate>false</rotate><includeFilterTransformer>false</includeFilterTransformer><threadCount>1</threadCount><threadAssignmentVariable></threadAssignmentVariable><validateResponse>true</validateResponse>{RESOURCES}<queueBufferSize>1000</queueBufferSize><reattachAttachments>true</reattachAttachments></destinationConnectorProperties>
{MLLP}
<serverMode>false</serverMode><remoteAddress>{host}</remoteAddress><remotePort>{port}</remotePort><overrideLocalBinding>false</overrideLocalBinding><localAddress>0.0.0.0</localAddress><localPort>0</localPort><sendTimeout>5000</sendTimeout><bufferSize>65536</bufferSize><maxConnections>10</maxConnections><keepConnectionOpen>false</keepConnectionOpen><checkRemoteHost>false</checkRemoteHost><responseTimeout>5000</responseTimeout><ignoreResponse>false</ignoreResponse><queueOnResponseTimeout>true</queueOnResponseTimeout><dataTypeBinary>false</dataTypeBinary><charsetEncoding>UTF-8</charsetEncoding><template>${{message.encodedData}}</template>
</properties>
{_transformer("transformer")}
{_transformer("responseTransformer", FORWARD if forward_reply else None)}
<filter version="{V}"><elements/></filter>
<transportName>TCP Sender</transportName><mode>DESTINATION</mode><enabled>true</enabled><waitForPrevious>false</waitForPrevious></connector>"""


def channel(cid: str, name: str, description: str, source: str, destinations: list[str]) -> str:
    return f"""<channel version="{V}"><id>{cid}</id><nextMetaDataId>{len(destinations) + 1}</nextMetaDataId><name>{name}</name><description>{escape(description)}</description><revision>1</revision>
{source}
<destinationConnectors>
{chr(10).join(destinations)}
</destinationConnectors>
<preprocessingScript>return message;</preprocessingScript><postprocessingScript>return;</postprocessingScript><deployScript>return;</deployScript><undeployScript>return;</undeployScript>
<properties version="{V}"><clearGlobalChannelMap>true</clearGlobalChannelMap><messageStorageMode>PRODUCTION</messageStorageMode><encryptData>false</encryptData><encryptAttachments>false</encryptAttachments><encryptCustomMetaData>false</encryptCustomMetaData><removeContentOnCompletion>false</removeContentOnCompletion><removeOnlyFilteredOnCompletion>false</removeOnlyFilteredOnCompletion><removeAttachmentsOnCompletion>false</removeAttachmentsOnCompletion><initialState>STARTED</initialState><storeAttachments>false</storeAttachments><metaDataColumns/><attachmentProperties version="{V}"><type>None</type><properties/></attachmentProperties>{RESOURCES}</properties>
</channel>"""


def channels() -> dict[str, tuple[str, str]]:
    monitor = lambda i: tcp_destination(i, "copy-to-monitor", MONITOR_HOST, MONITOR_PORT, forward_reply=False)  # noqa: E731
    return {
        ORDERS: ("Orders", channel(ORDERS, "Orders", "Synthetic lab. Facility orders go to the RIS. A copy goes to the monitor. The RIS's reply goes to the monitor through Outcomes.",
                                   tcp_source(6661), [tcp_destination(1, "to-ris", "ris", 6700, forward_reply=True), monitor(2)])),
        RESULTS: ("Results", channel(RESULTS, "Results", "Synthetic lab. Final reports go to the facility inbox. A copy goes to the monitor. The inbox's reply goes to the monitor through Outcomes.",
                                     tcp_source(6662), [tcp_destination(1, "to-facility-inbox", "facility-inbox", 6701, forward_reply=True), monitor(2)])),
        OUTCOMES: ("Outcomes", channel(OUTCOMES, "Outcomes", "Synthetic lab. Carries each destination's own acknowledgment (AA, AE or AR) to the monitor.",
                                       channel_reader_source(), [monitor(1)])),
    }


# ---------------------------------------------------------------- the API


class Engine:
    def __init__(self) -> None:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)  # the engine's own self-signed certificate, on 127.0.0.1
        self.s = requests.Session()
        self.s.verify = False
        self.s.headers["X-Requested-With"] = "OpenAPI"

    def wait(self, seconds: int = 180) -> None:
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
        r = self.s.post(f"{API}/users/_login", data={"username": user, "password": password}, timeout=10)
        return r.status_code == 200 and "SUCCESS" in r.text

    def secure_admin(self, password: str) -> str:
        """Leave the engine with the generated admin password and no default login."""
        if self.login("admin", "admin"):
            r = self.s.put(f"{API}/users/1/password", data=password, headers={"Content-Type": "text/plain"}, timeout=10)
            if r.status_code not in (200, 204):
                raise SystemExit(f"could not change the admin password: HTTP {r.status_code}")
            changed = "changed from the default"
        else:
            changed = "already changed"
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


def connect() -> Engine:
    e = Engine()
    e.wait()
    if not e.login("admin", env()["OIE_ADMIN_PASSWORD"]):
        raise SystemExit("could not log in to the engine with the password in lab/.env; run lab\\up.ps1")
    return e


def main() -> None:
    e = Engine()
    e.wait()
    print("engine admin password:", e.secure_admin(env()["OIE_ADMIN_PASSWORD"]))
    chans = channels()
    for cid, (name, xml) in chans.items():
        e.put_channel(cid, xml)
    e.deploy(list(chans))
    end = time.monotonic() + 60
    while time.monotonic() < end:
        st = e.statuses()
        if all(st.get(c, {}).get("state") == "STARTED" for c in chans):
            break
        time.sleep(1)
    else:
        raise SystemExit(f"channels did not start: { {v['name']: v['state'] for v in e.statuses().values()} }")
    OUT.mkdir(parents=True, exist_ok=True)
    for cid, (name, _) in chans.items():
        text = e.export(cid)
        text = "\n".join(line for line in text.splitlines() if "<time>" not in line and "<timezone>" not in line)  # keep the export stable between runs
        (OUT / f"{name.lower()}.xml").write_text(text + "\n", encoding="utf-8", newline="\n")
        print(f"channel {name}: STARTED, export saved")


if __name__ == "__main__":
    sys.exit(main())

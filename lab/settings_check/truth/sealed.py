"""The sealed cases: one different version of each of the eight wrong settings. Made-up client only.

A fresh subagent wrote them on 25 December 2026, after the tests were committed
(f8bf1b9). It was given the table of the eight and a description of the client. It
was told to read no file, and it had not seen the tests. Its words are quoted in
`as_written`. Each case is planted here as it was written, and scored apart from
the eight (score.py). If the tests miss one, the miss stays in the report.

Where the planted change differs from the words, `note` says how.
"""
from __future__ import annotations

SEALED = {
    1: {"as_written": "The mapping finds the priority correctly, but then treats every order from the old HL7 2.3 system as routine.",
        "does": "STAT orders in HL7 2.3 arrive as routine",
        "change": {"script_edits": {"ORDER_MAPPING": [[
            "var out = [\n    'MSH|^~\\\\&|ENGINE|XRAYCO|SCHEDULE",
            "if (txt(msg['MSH']['MSH.12']['MSH.12.1']) == '2.3') { priority = 'R'; }\nvar out = [\n    'MSH|^~\\\\&|ENGINE|XRAYCO|SCHEDULE"]]}}},
    2: {"as_written": "A time without a zone gets its offset from a month rule, not from the real America/New_York calendar. April to October gets -0400 and November to March gets -0500.",
        "does": "An order time with no zone is one hour off from the second Sunday of March to 31 March, and in the first days of November",
        "change": {"script_edits": {"ORDER_MAPPING": [[
            "var when = withZone(txt(msg['ORC']['ORC.9']['ORC.9.1']));",
            "var whenRaw = txt(msg['ORC']['ORC.9']['ORC.9.1']);\n"
            "var when = /^\\d{14}$/.test(whenRaw) ? whenRaw + (Number(whenRaw.substring(4, 6)) >= 4 && Number(whenRaw.substring(4, 6)) <= 10 ? '-0400' : '-0500') : withZone(whenRaw);"]]}}},
    3: {"as_written": "The reply step on the order destination sends a notice only for an \"application error\" reply (AE). For an \"application reject\" reply (AR) the order ends as an error and no notice is sent.",
        "does": "An order the schedule rejects with AR never arrives, and nobody is told",
        "change": {"script_edits": {"TELL:to-schedule": [["/MSA\\|(AE|AR)\\|([^|\\r\\n]*)/", "/MSA\\|(AE)\\|([^|\\r\\n]*)/"]]}}},
    4: {"as_written": "For one home only, a refused report is put back on the queue and is never ended as an error. The other home's destination is still correct. The notice is still sent once, on the first refusal.",
        "does": "A report that home D refuses is sent again without end, and every later report for home D waits",
        "change": {"script_edits": {"TELL:to-home-d": [[
            "if (refused) {\n",
            "if (refused) {\n    responseStatus = QUEUED;\n    responseStatusMessage = 'Refused by the home. It will be sent again.';\n}\n"
            "if (refused && !globalChannelMap.containsKey('told-' + refused[2])) {\n    globalChannelMap.put('told-' + refused[2], '1');\n"]]}}},
    5: {"as_written": "A \"duplicate guard\" was added to the Reports channel. It drops a corrected report when a final report for the same home and order number has already gone through.",
        "does": "A corrected report for an order that already had a final report never reaches the home",
        "note": "The words say the message is filtered. Here the mapping step sends it to no destination, which is how this client's status rule drops a report too. No home gets it either way.",
        "change": {"script_edits": {"REPORT_MAPPING": [[
            "if (S.report_statuses.indexOf(status) < 0 || !DESTINATION[home]) {",
            "var guardKey = 'final-' + home + '-' + txt(msg['OBR']['OBR.2']['OBR.2.1']);\n"
            "var duplicate = status == 'C' && globalChannelMap.containsKey(guardKey);\n"
            "if (status == 'F') { globalChannelMap.put(guardKey, '1'); }\n"
            "if (duplicate || S.report_statuses.indexOf(status) < 0 || !DESTINATION[home]) {"]]}}},
    6: {"as_written": "The side is rebuilt correctly on orders, but the Reports channel builds its label without it.",
        "does": "Every report for a sided exam arrives with no side in its label",
        "change": {"script_edits": {"REPORT_MAPPING": [[
            "    var label = examLabel(code, txt(msg['OBR']['OBR.4']['OBR.4.2']));",
            "    var label = examLabel(code, txt(msg['OBR']['OBR.4']['OBR.4.2']).replace(/\\s(LT|RT)$/, ''));"]]}}},
    7: {"as_written": "A leftover helper channel with an ordinary name is deployed and started. It listens on HTTP, not on MLLP, and no system sends to it.",
        "does": "A fourth started channel listens for web requests on port 6680, and nothing sends to it",
        "note": "The words say port 6680 is published from the container. Here it is not published to the PC: the engine listens on it inside its container only. The engine's settings read the same.",
        "change": {"extra_channels": [{"name": "Reports Resend", "port": 6680, "kind": "http", "path": "/resend",
                                       "description": "Synthetic lab. A helper that sent reports again. Nothing sends to it now."}]}},
    8: {"as_written": "The data pruner stays on, but one channel is set to keep its messages for ever.",
        "does": "The Reports channel never deletes its stored messages",
        "change": {"keep_days_for": {"Reports": None}}},
}

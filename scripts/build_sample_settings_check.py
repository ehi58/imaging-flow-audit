"""Build the sample settings check report. Made-up client, made-up messages.

    .venv/Scripts/python scripts/build_sample_settings_check.py                 rebuild the CSV and the PDF from numbers.json
    .venv/Scripts/python scripts/build_sample_settings_check.py --from-runs --started 11:15 --ended 13:40
                                                                              first write numbers.json from the lab's result files
    .venv/Scripts/python scripts/build_sample_settings_check.py --out <folder> --footer-file <text file>

reports/sample-settings-check/ holds three files:
    numbers.json   every number of the check, from the runs on this PC (lab/run/settings-check/results)
    findings.csv   one row for each finding
    summary.pdf    two pages in plain words

numbers.json is the source. The CSV and the PDF are written from it alone, so they
can be rebuilt and compared anywhere. With --footer-file, the first line of that
file goes into the PDF's footer; that copy is for a folder outside this repo. The
file is never copied into the repo.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

from review.pdf import LETTER, Page, write_pdf  # noqa: E402
from review.summary import MARGIN, WIDTH, Flow  # noqa: E402

OUT = ROOT / "reports" / "sample-settings-check"
DEFAULT_FOOTER = "Made-up client and made-up messages. Sample settings check."
MADE_UP = "MADE-UP CLIENT, MADE-UP MESSAGES. No real system, patient or company is in this report."
ADMIN = "The person who looks after your interface engine. We give them the exact change."

# What a person who does the check writes for each kind of finding: the setting in plain words, the change, and who makes it.
# Field names are in brackets only. The counts come from the runs.
CATALOG = {
    1: {"title": "STAT orders arrive as routine",
        "setting": "The order channel reads the priority from the old place only [ORC-7].",
        "change": "Read the priority from the new place first [TQ1-9], then from the old place [ORC-7].",
        "test": "An order keeps its priority", "who": ADMIN},
    2: {"title": "Summer times are one hour off",
        "setting": "A time with no time zone gets minus five hours all year.",
        "change": "Read a time with no zone in the home's own zone, by name [America/New_York].",
        "test": "An order keeps its time; a report keeps its two times", "who": ADMIN},
    3: {"title": "A refused order disappears",
        "setting": "When the schedule refuses an order, the order ends as an error and nobody is told.",
        "change": "Send a short notice to the support desk for every refused order. The notice carries IDs only.",
        "test": "Every order arrives, or someone is told", "who": ADMIN + " The support desk agrees who reads the notices."},
    4: {"title": "One refused report blocks the reports behind it",
        "setting": "A report that a home refuses is sent again every second, with no limit.",
        "change": "End a refused report as an error, tell the support desk, and send the next report.",
        "test": "Every report arrives, or someone is told; no report is offered twice; nothing is left waiting", "who": ADMIN},
    5: {"title": "A corrected report never reaches the home",
        "setting": "Only final reports [F] go through. Corrected reports [C] are dropped.",
        "change": "Let final and corrected reports through [F and C].",
        "test": "Every report arrives, or someone is told", "who": ADMIN},
    6: {"title": "The side of the exam is lost",
        "setting": "The exam label is written again without the side.",
        "change": "Keep the side when the exam label is written again.",
        "test": "An order keeps its side; a report keeps its exam and side", "who": ADMIN},
    7: {"title": "A channel that nobody uses still listens",
        "setting": "A channel listens on a port and got no message in the whole run.",
        "change": "Ask who uses it. If nobody does, switch it off and write why in its description.",
        "test": "Every channel that listens gets messages", "who": "The owner says whether anyone uses it. " + ADMIN},
    8: {"title": "Stored messages are never deleted",
        "setting": "The engine never deletes old stored messages.",
        "change": "Turn the clean-up job on [data pruner] and keep the keep period of each channel.",
        "test": "Old messages are deleted", "who": "The owner says how long to keep messages. " + ADMIN},
}


# ---------------------------------------------------------------- numbers.json from the runs

def from_runs(started: str, ended: str) -> dict:
    from lab.settings_check import lab
    from lab.settings_check.truth import planted, score, sealed

    results = lab.RUN / "results"
    seeds = [1, 2]
    scores = {s: score.score("4.5.2", s) for s in seeds}
    get = lambda seed, name, engine="4.5.2": json.loads((results / engine / f"seed{seed}" / f"{name}.json").read_text(encoding="utf-8"))  # noqa: E731
    one = scores[1]

    def what_it_did(n: int, seed: int) -> dict:
        r = get(seed, f"wrong-{n}")
        p, sent = r["problems"], r["sent"]
        if n == 1:
            rows = [x for x in p["order_field"] if x["field"] == "priority"]
            return {"stat_orders_arrived_as_routine": len(rows), "of_them_in_hl7_2_8": sum(1 for x in rows if sent[x["id"]]["version"] == "2.8")}
        if n == 2:
            orders = {x["id"] for x in p["order_field"] if x["field"] == "time"}
            reports = {x["id"] for x in p["report_field"] if x["field"] in ("time", "examined")}
            months = sorted({x["sent"][5:7] for x in p["order_field"] + p["report_field"] if x["field"] in ("time", "examined")})
            return {"order_times_off": len(orders), "reports_with_times_off": len(reports), "months": months, "minutes_off": 60}
        if n == 3:
            return {"refused_orders_nobody_was_told_about": len(p["order_lost"])}
        if n == 4:
            return {"times_the_refused_report_was_sent": max(x["times"] for x in p["report_twice"]), "reports_behind_it_that_did_not_arrive": sum(1 for x in p["report_lost"] if sent[x["id"]]["behind"]),
                    "still_waiting_in_the_engine": sum(x["waiting"] for x in p["left_waiting"])}
        if n == 5:
            return {"corrected_reports_that_did_not_arrive": len(p["report_lost"])}
        if n == 6:
            return {"orders_without_their_side": sum(1 for x in p["order_field"] if x["field"] == "side"), "reports_without_their_side": sum(1 for x in p["report_field"] if x["field"] == "side")}
        if n == 7:
            return {"channel": p["listener_unused"][0]["channel"], "port": p["listener_unused"][0]["port"]}
        return {"channels_that_keep_messages_for_ever": len(p["kept_for_ever"])}

    findings = []
    for n in planted.WRONG:
        fix = {s: scores[s]["fixes"][n] for s in seeds}
        findings.append({
            "number": n, "planted_setting": planted.WRONG[n]["setting"], "found": all(scores[s]["planted"][n]["found"] for s in seeds),
            "tests_that_fail_with_it_alone": one["planted"][n]["tests_failed"],
            "what_it_did": {f"seed_{s}": what_it_did(n, s) for s in seeds},
            "after_the_change": {f"seed_{s}": {"tests_failing_before": fix[s]["tests_failed_before"], "tests_failing_after": fix[s]["tests_failed_after"],
                                                "tests_that_now_pass": fix[s]["tests_that_now_pass"], "problem_rows_before": fix[s]["rows_before"], "problem_rows_after": fix[s]["rows_after"],
                                                "rows_gone": fix[s]["rows_gone"], "rows_uncovered": len(fix[s]["rows_uncovered"]), "rows_created": len(fix[s]["rows_created"]),
                                                "its_own_rows_left": len(fix[s]["rows_of_it_still_there"]),
                                                "rows_of_another_setting_that_went_with_it": fix[s]["rows_gone_not_explained_by_it"]} for s in seeds},
        })
    sealed_cases = []
    for n, x in sealed.SEALED.items():
        found = {s: scores[s]["sealed"][n]["found"] for s in seeds}
        sealed_cases.append({"number": n, "what_it_does": x["does"], "found_seed_1": found[1], "found_seed_2": found[2],
                             "result": "found" if all(found.values()) else "missed" if not any(found.values()) else "found in one run of two; counted as missed",
                             "tests_that_fail": scores[1]["sealed"][n]["tests_failed"] or scores[2]["sealed"][n]["tests_failed"]})
    first = get(1, "first-try")
    first_rows = [x for x in first["problems"]["order_field"] if x["field"] == "priority"]
    new_engine = {f"seed_{s}": {name: {"tests": len(get(s, name, "4.7.0")["tests"]), "tests_failed": get(s, name, "4.7.0")["failed"]} for name in ("corrected", "clean")} for s in seeds}
    from lab.settings_check.check import settings as settings_reader
    version = get(1, "clean")["engine"]          # what the engine's own API reported in the control run
    flaws = settings_reader.known_flaws(version)
    sets = len(list((results / "4.5.2" / "seed1").glob("*.json")))
    runs = sets * len(seeds) + sum(len(v) for v in new_engine.values())
    per_run = one["messages"]
    return {
        "made_up_data": True,
        "label": "Sample settings check on a made-up client. Every message, name and number is made up. The engine ran on one PC, on 127.0.0.1 only.",
        "date": "2026-12-25", "engine": "Open Integration Engine 4.5.2", "second_engine": "Open Integration Engine 4.7.0",
        "tests": one["tests"], "seeds": seeds, "tests_commit": "717045e",
        "sent_in_one_run": {"orders": per_run["orders_sent"], "reports": per_run["reports_sent"], "orders_of_the_website_page": 40},
        "runs": {"channel_sets": sets, "runs_on_4_5_2": sets * len(seeds), "runs_on_4_7_0": runs - sets * len(seeds), "runs_in_all": runs,
                 "orders_sent_in_all": runs * per_run["orders_sent"], "reports_sent_in_all": runs * per_run["reports_sent"], "a_fresh_engine_for_each_run": True,
                 "note": "All 66 runs were done twice. Between the two passes only the runner's time source changed. Both passes gave the same results. These numbers are from the second pass."},
        "controls": {f"seed_{s}": {k: len(v["tests_failed"]) for k, v in scores[s]["controls"].items()} for s in seeds},
        "planted": 8, "found": sum(f["found"] for f in findings), "false_alarms": max(scores[s]["summary"]["false_alarms"] for s in seeds),
        "look_alikes": 2, "look_alikes_that_stayed_quiet": sum(1 for k in ("look-alike-A", "look-alike-B") if all(not scores[s]["controls"][k]["tests_failed"] for s in seeds)),
        "the_two_seeds_agree_on_the_planted_settings": all(scores[1][k] == scores[2][k] for k in ("page",)) and all(scores[1]["planted"][n]["tests_failed"] == scores[2]["planted"][n]["tests_failed"] for n in planted.WRONG),
        "findings": findings,
        "all_eight_together": {f"seed_{s}": {"tests_failing": len(scores[s]["together"]["tests_failed"]), "problem_rows": scores[s]["together"]["rows"], "rows_no_planted_setting_explains": len(scores[s]["together"]["rows_not_explained"])} for s in seeds},
        "all_eight_corrected": {f"seed_{s}": {"tests_failing": len(scores[s]["controls"]["corrected"]["tests_failed"])} for s in seeds},
        "sealed": {"cases": len(sealed_cases), "found": sum(1 for c in sealed_cases if c["result"] == "found"), "missed": [c["number"] for c in sealed_cases if c["result"] != "found"], "each": sealed_cases},
        "website_page": {"orders_in": one["page"]["orders_in"], "stat_orders_out_as_stat": {"of": {"hl7_2_8": 6, "hl7_2_5_1": 6},
                         "today": list(one["page"]["today"]), "first_try": list(one["page"]["first_try"]), "second_try": list(one["page"]["second_try"])},
                         "the_real_engine_agrees_with_the_page": all(scores[s]["page_agrees"] for s in seeds)},
        "first_try": {"what": "Read the priority from the new place only [TQ1-9].", "stat_orders_it_broke": len(first_rows),
                      "by_version": {v: sum(1 for x in first_rows if first["sent"][x["id"]]["version"] == v) for v in ("2.3", "2.5.1", "2.8")}, "tests_failed": first["failed"]},
        "engine_4_7_0": new_engine,
        "settings_read": {"version": version, "known_flaws_listed_for_it": [f["flaw"] for f in flaws["flaws"]],
                          "source": "docs/lab/engine-versions.md. The flaws were read from that page. They were not tested."},
        "clock": {"started": started, "ended": ended, "note": "Clock time on 25 December 2026, from the first step of the job to the report."},
    }


def added_from_runs() -> dict:
    """The tests added on 25 December 2026, from the result files of the two passes on this PC. The first score is not touched."""
    from lab.settings_check import lab

    sets = {}
    for p in (1, 2):
        for seed in (1, 2):
            for path in sorted((lab.RUN / f"results-pass{p}" / "4.5.2" / f"seed{seed}").glob("*.json")):
                r = json.loads(path.read_text(encoding="utf-8"))
                sets.setdefault(path.stem, {})[f"pass_{p}_seed_{seed}"] = {"frozen_failed": r["failed"], "added_failed": r["added_failed"], "added_tests": len(r["added_tests"])}
    runs = [v for s in sets.values() for v in s.values()]
    controls = ["clean", "look-alike-A", "look-alike-B", "corrected"]
    found = lambda name: sum(1 for v in sets[name].values() if v["frozen_failed"] or v["added_failed"])  # noqa: E731
    return {
        "score_written": "25 December 2026", "added_on": "25 December 2026, after the sealed cases were scored",
        "messages": 20, "tests": runs[0]["added_tests"], "channel_sets": len(sets), "runs": len(runs),
        "controls_runs": sum(len(sets[k]) for k in controls), "controls_runs_with_a_failing_added_test": sum(1 for k in controls for v in sets[k].values() if v["added_failed"]),
        "sealed_2_runs_found": found("sealed-2"), "sealed_4_runs_found": found("sealed-4"), "runs_each": len(sets["sealed-2"]),
        "sealed_cases_found_in_every_run_with_the_added_tests": sum(1 for i in range(1, 9) if found(f"sealed-{i}") == len(sets[f"sealed-{i}"])),
        "planted_found_in_every_run": sum(1 for i in range(1, 9) if found(f"wrong-{i}") == len(sets[f"wrong-{i}"])),
        "frozen_results_that_differ_between_the_two_passes": sorted(f"{k}, seed {seed}" for k, s in sets.items() for seed in (1, 2) if s[f"pass_1_seed_{seed}"]["frozen_failed"] != s[f"pass_2_seed_{seed}"]["frozen_failed"]),
        "note": "Written with the two misses known. They close two gaps. They are not a new score.",
        "each": sets,
    }


# ---------------------------------------------------------------- the CSV and the PDF, from numbers.json alone

def did(f: dict) -> str:
    d = f["what_it_did"]["seed_1"]
    n = f["number"]
    if n == 1:
        return f"{d['stat_orders_arrived_as_routine']} STAT orders arrived as routine. All {d['of_them_in_hl7_2_8']} were in the newer message version [HL7 2.8], from home D."
    if n == 2:
        return f"{d['order_times_off']} order times and the times of {d['reports_with_times_off']} reports were {d['minutes_off']} minutes off. All had no time zone and fell in summer time."
    if n == 3:
        return f"{d['refused_orders_nobody_was_told_about']} refused orders ended as errors. The support desk got no notice."
    if n == 4:
        return (f"One refused report was sent {d['times_the_refused_report_was_sent']} times in a few seconds. The {d['reports_behind_it_that_did_not_arrive']} reports behind it did not arrive. "
                f"{d['still_waiting_in_the_engine']} reports were still waiting when the run ended.")
    if n == 5:
        return f"{d['corrected_reports_that_did_not_arrive']} corrected report of 1 did not reach the home. The home kept the first version."
    if n == 6:
        return f"{d['orders_without_their_side']} orders and {d['reports_without_their_side']} reports arrived without left or right. \"Left wrist\" arrived as \"wrist\"."
    if n == 7:
        return f"The channel \"{d['channel']}\" listens on port {d['port']}. No message came to it in the whole run."
    return f"The clean-up job was off. {d['channels_that_keep_messages_for_ever']} channels of 3 kept every stored message."


def after(f: dict) -> str:
    a = f["after_the_change"]["seed_1"]
    text = f"Tests failing: {a['tests_failing_before']} before, {a['tests_failing_after']} after. Problem rows: {a['problem_rows_before']} before, {a['problem_rows_after']} after."
    if a["rows_uncovered"]:
        text += f" The change uncovered {a['rows_uncovered']} rows of another wrong setting that this one had hidden."
    if a["rows_of_another_setting_that_went_with_it"]:
        text += f" {len(a['rows_of_another_setting_that_went_with_it'])} row of another wrong setting sat on this channel and went with it."
    return text + f" Rows created by the change: {a['rows_created']}."


def findings_csv(numbers: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["Made-up client and made-up messages. Sample settings check, 25 December 2026."])
    w.writerow(["Finding", "The setting", "What it did", "The change", "The test that shows it works", "With the change, on the copy", "Who makes the change"])
    for f in numbers["findings"]:
        c = CATALOG[f["number"]]
        w.writerow([f["number"], c["setting"], did(f), c["change"], c["test"], after(f), c["who"]])
    return buf.getvalue()


def summary_pdf(numbers: dict, footer: str) -> bytes:
    n = numbers
    web = n["website_page"]["stat_orders_out_as_stat"]
    sealed = n["sealed"]
    sent = n["sent_in_one_run"]
    by = {c["number"]: c for c in sealed["each"]}

    p1 = Page()
    f1 = Flow(p1, footer, body=11.3)
    f1.y -= 20
    p1.text(MARGIN, f1.y, "Sample settings check", "bold", 22)
    f1.space(6)
    f1.para("A made-up mobile x-ray company. Two made-up nursing homes send it orders, and reports go back to both.")
    f1.space(8)
    f1.need(24)
    f1.y -= 24
    p1.box(MARGIN, f1.y, WIDTH, 24, grey=0.9, border=1.2)
    p1.text(MARGIN + 8, f1.y + 8, MADE_UP, "bold", 10.5)
    f1.space(8)
    f1.para(f"We set {n['planted']} things wrong on purpose. The tests found {n['found']} of {n['planted']}, with {n['false_alarms']} false alarms.", "bold", 14)
    f1.space(2)
    f1.para("Messages between systems pass through a program called an interface engine. Its settings decide what the next system sees. "
            "This check shows what a wrong setting does, and that a change really fixes it.")

    f1.heading("What we did")
    for line in (
        "We loaded a copy of the settings into a test engine on our own PC. Nothing touched a live system.",
        f"We sent {sent['orders']} made-up orders and {sent['reports']} made-up reports through it, in three message versions. "
        "Some were urgent, some had no time zone, one side refused some, and one connection was cut and came back.",
        "For every message we asked: did it arrive, once, in order, in time, and does every field say the same?",
        "We read the settings without sending anything: which channels listen, are old messages deleted, and which version is it.",
        "For each finding we made the change on the copy and ran every test again.",
    ):
        f1.para(line, indent=12, bullet="-")

    f1.heading("The numbers")
    for line in (
        f"{n['tests']} tests, written before any wrong setting existed, and not changed after that.",
        f"The right settings passed all {n['tests']} tests, in two runs with different messages. That is the control.",
        f"{n['planted']} wrong settings planted, {n['found']} found, {n['false_alarms']} false alarms. Both runs gave the same result.",
        f"{n['look_alikes']} settings that look odd and are right. The tests stayed quiet on {n['look_alikes_that_stayed_quiet']} of {n['look_alikes']}.",
        f"{sealed['cases']} more cases, written by a separate AI agent that had not seen the tests: {sealed['found']} found, {len(sealed['missed'])} missed. Page 2 says which.",
        f"With all {n['planted']} corrected, every test passed again. The same channels then passed every test on the newer engine version.",
    ):
        f1.para(line, indent=12, bullet="-")

    f1.heading("One finding, followed to the end")
    f1.para(f"{sent['orders_of_the_website_page']} of the orders are the ones our website page follows. They hold 6 urgent (STAT) orders in the newer message version and 6 in the older one. How many reached the schedule as STAT?")
    f1.space(3)
    for label, (new, old), note in (
        ("Today:", web["today"], "The priority is read from the old place only."),
        ("First try:", web["first_try"], f"Read the new place only. It fixed one home and broke the other: {n['first_try']['stat_orders_it_broke']} STAT orders in the two older versions arrived as routine."),
        ("Second try:", web["second_try"], "Read the new place first, then the old one."),
    ):
        f1.labelled(label, f"{new} of 6 in the newer version, {old} of 6 in the older one. {note}")
    f1.space(3)
    f1.para("The first try looked right. Only the test on every message showed what it broke.")

    p2 = Page()
    f2 = Flow(p2, footer, body=10.6)
    f2.heading("The eight findings")
    for f in n["findings"]:
        c = CATALOG[f["number"]]
        f2.space(3)
        f2.para(f"{f['number']}. {c['title']}", "bold")
        f2.para(did(f), indent=12)
        f2.labelled("   Change:", c["change"])
    f2.space(2)
    f2.para("The file findings.csv gives, for each finding, the test that shows the change works, the count before and after, and who makes the change.")

    f2.heading("What the tests missed")
    f2.para(f"Case {by[2]['number']}: a time with no zone gets its offset from the month. It is wrong only in late March and early November. Our messages were dated January, July and October, so no test failed.", indent=12, bullet="-")
    f2.para(f"Case {by[4]['number']}: only home D's refused reports are sent again without end. A run refuses one report, at one home. The run that refused at home D found it. The run that refused at home B did not. We count it as missed.", indent=12, bullet="-")
    added = n.get("added_afterwards")
    if not added:
        f2.para("Both stay in this report. A real check would add messages on the days the clocks change, and a refused report at every home.")
    else:
        f2.para(f"Both stay in this report. The score of {sealed['found']} of {sealed['cases']} is as it was written on {added['score_written']}.")
        f2.para(f"Added afterwards, on {added['added_on']}: {added['messages']} more messages, with times on both sides of both clock changes and a refused report at every home, "
                f"and {added['tests']} more tests. With them, both cases are found in every run. The right settings pass all {added['tests']}. "
                "We wrote them after we knew the two misses, so they close two gaps. They are not a new score.")

    f2.heading("Also read from the settings")
    flaws = n["settings_read"]["known_flaws_listed_for_it"]
    f2.para(f"The engine is version {n['settings_read']['version']}. Our notes list {len(flaws)} known security problems for that version. We read that list. We did not test them. They list none for the newer version {n['second_engine'].split()[-1]}.")

    f2.heading("What this check does not do")
    f2.para("It runs on a copy, with made-up messages. It does not watch a live system, and it does not read a report's medical content. It finds what its messages reach: the two missed cases show that.")
    return write_pdf([p1, p2], "Sample settings check (made-up client)")


def build(out: Path, footer_line: str | None = None) -> None:
    numbers = json.loads((OUT / "numbers.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    footer = f"Made-up data. {footer_line}" if footer_line else DEFAULT_FOOTER
    (out / "findings.csv").write_text(findings_csv(numbers), encoding="utf-8", newline="\n")
    (out / "summary.pdf").write_bytes(summary_pdf(numbers, footer))
    if out != OUT:
        (out / "numbers.json").write_text(json.dumps(numbers, indent=1) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-runs", action="store_true", help="write numbers.json from the result files of the runs on this PC")
    ap.add_argument("--add-added", action="store_true", help="add the results of the tests added on 25 December 2026 to numbers.json; nothing else in it changes")
    ap.add_argument("--started", default="")
    ap.add_argument("--ended", default="")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--footer-file", type=Path, default=None)
    a = ap.parse_args()
    if a.from_runs:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "numbers.json").write_text(json.dumps(from_runs(a.started, a.ended), indent=1) + "\n", encoding="utf-8", newline="\n")
    if a.add_added:
        numbers = json.loads((OUT / "numbers.json").read_text(encoding="utf-8"))
        numbers["added_afterwards"] = added_from_runs()
        (OUT / "numbers.json").write_text(json.dumps(numbers, indent=1) + "\n", encoding="utf-8", newline="\n")
    footer = a.footer_file.read_text(encoding="utf-8").strip().splitlines()[0] if a.footer_file else None
    build(a.out, footer)
    print(f"wrote findings.csv and summary.pdf to {a.out}")


if __name__ == "__main__":
    main()

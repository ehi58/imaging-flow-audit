"""The rulebook's own gates. CI runs these with the rest of the tests.

Each gate has a control beside it: a rule file that is known to be good passes,
and the same file with one thing broken fails. A gate that cannot fail proves nothing.
"""
from __future__ import annotations

import copy
import re
from datetime import date
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / "rulebook"
SCHEMA = yaml.safe_load((BOOK / "schema" / "rule.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())
FILES = sorted((BOOK / "rules").glob("*.yaml"))
RULES = {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in FILES}
CATALOG = (ROOT / "docs" / "error-catalog.md").read_text(encoding="utf-8")
# Words a rule may not use about a claim. A rule flags a record for review and stops there.
ACCUSING = re.compile(r"\b(fraud\w*|illegal\w*|abus\w+|crim\w+|kickback\w*)\b", re.I)


def errors(rule: dict) -> list[str]:
    return sorted(e.message for e in VALIDATOR.iter_errors(rule))


def planted_cases() -> set[str]:
    """Every seeded case the error catalog names, as 'E12:r0070_multi_patient', and every case the billing review's
    injectors plant, as 'E12b:two_patients_both_medicare' (round 4)."""
    out: set[str] = set()
    import importlib
    import pkgutil

    import review.plants as plants
    for m in pkgutil.iter_modules(plants.__path__):
        if m.name.startswith("e"):
            key = m.name[0].upper() + m.name[1:]
            out |= {f"{key}:{v}" for v in importlib.import_module(f"review.plants.{m.name}").VARIANTS}
    for block in re.split(r"\n### ", CATALOG)[1:]:
        eid = block[:3]
        flat = re.sub(r"\s+", " ", block)
        for label in ("**Variants:**", "**Hold-out:**"):
            if label in flat:
                part = flat[flat.index(label):]
                part = part[:part.index("- **", 5)] if "- **" in part[5:] else part
                out |= {f"{eid}:{v}" for v in re.findall(r"`([a-z0-9_]+)`", part)}
    return out


def test_there_are_rules_to_check():
    # Zero files would satisfy every loop below at once.
    assert len(FILES) >= 23
    assert {r["id"][:3] for r in RULES.values()} == {"PXR", "DQ-", "PAY"}


@pytest.mark.parametrize("name", sorted(RULES))
def test_each_rule_file_meets_the_schema(name):
    rule = RULES[name]
    assert errors(rule) == []
    assert rule["id"] == name, "the file is named after the rule's id"
    assert rule["changelog"][-1]["version"] == rule["version"], "the last changelog line is the rule's version"


def test_the_schema_refuses_a_broken_rule():
    good = RULES["PXR-001"]
    assert errors(good) == []                                   # the control
    for breakage in (
        lambda r: r.pop("sources"),
        lambda r: r["plain_language"].pop("does_not_prove"),
        lambda r: r.update(severity="fatal"),
        lambda r: r.update(effective_from="1 January 2025"),
        lambda r: r["sources"][0].update(url="http://example.org/x"),
        lambda r: r["sources"][0].update(sha256="abc"),
        lambda r: r["sources"][0].pop("read_on"),
        lambda r: r.update(id="PXR-1"),
        lambda r: r.update(extra_field=1),
    ):
        bad = copy.deepcopy(good)
        breakage(bad)
        assert errors(bad), "a broken rule passed the schema"


def pair_for_the_current_text(rule: dict) -> dict:
    """The two written cases that the gate reads: the later pair when the rule has one, and the first pair when not."""
    return rule["cases_round_5"] if "cases_round_5" in rule else rule["cases"]


def test_an_active_rule_needs_a_check_a_source_and_both_kinds_of_test():
    active = copy.deepcopy(RULES["PXR-002"])                    # a rule with one pair of cases
    assert active["status"] == "active" and "cases_round_5" not in active and errors(active) == []   # the control
    for breakage in (
        lambda r: r.pop("cases"),                               # round 4: the two written cases
        lambda r: r["cases"].update(breaks_the_rule={"first_run": "wrong", "now": "wrong"}),
        lambda r: r.update(check=None),
        lambda r: r.update(sources=[]),
        lambda r: r["tests"].update(positive=[]),
        lambda r: r["tests"].update(negative=[]),
    ):
        bad = copy.deepcopy(active)
        breakage(bad)
        assert errors(bad), "an active rule passed without a check, a source or a test"


def test_a_rule_with_a_wrong_case_for_its_current_text_stays_a_draft():
    """28 December 2026: the gate reads the pair written for the rule's current text, and it opens no further. PXR-001
    has a first pair with a wrong answer and a second pair, for the narrowed text, that is right. It may be active. The
    same rule with a wrong case in the second pair may not."""
    wrong, right = {"first_run": "wrong", "now": "wrong"}, {"first_run": "right", "now": "right"}
    rule = RULES["PXR-001"]
    assert rule["status"] == "active" and errors(rule) == []                       # the control
    assert rule["cases"]["breaks_the_rule"]["now"] == "wrong", "the first pair keeps its wrong answer"
    assert pair_for_the_current_text(rule) is rule["cases_round_5"]
    for which in ("breaks_the_rule", "look_alike"):
        for answer in (wrong, {"first_run": "right", "now": "not run"}):
            bad = copy.deepcopy(rule)
            bad["cases_round_5"][which] = answer
            assert errors(bad), f"active with a case for its current text that is {answer['now']}: {which}"
            assert errors(bad | {"status": "draft"}) == [], "as a draft the same file is fine"
    # A right first pair does not make up for a wrong later pair.
    bad = copy.deepcopy(rule)
    bad["cases"]["breaks_the_rule"] = right
    bad["cases_round_5"]["look_alike"] = wrong
    assert errors(bad)
    # A rule whose only pair is the later one: PXR-007. The same gate.
    only = copy.deepcopy(RULES["PXR-007"])
    assert "cases" not in only and only["status"] == "active" and errors(only) == []
    only["cases_round_5"]["breaks_the_rule"] = wrong
    assert errors(only)
    # No pair at all: not active.
    none = copy.deepcopy(RULES["PXR-007"])
    none.pop("cases_round_5")
    assert errors(none)
    # And no rule file is active with a wrong case for its current text.
    for name, r in RULES.items():
        if r["status"] == "active":
            pair = pair_for_the_current_text(r)
            assert (pair["breaks_the_rule"]["now"], pair["look_alike"]["now"]) == ("right", "right"), name


@pytest.mark.parametrize("name", sorted(RULES))
def test_a_check_that_is_named_exists(name):
    check = RULES[name]["check"]
    if check is not None:
        assert (ROOT / check).is_file(), f"{name} points to {check}, which does not exist"


def test_the_check_gate_can_fail():
    assert (ROOT / RULES["PXR-001"]["check"]).is_file()
    assert not (ROOT / "dbt/tests/audit/E99_no_such_check.sql").is_file()


@pytest.mark.parametrize("name", sorted(RULES))
def test_each_named_test_case_is_a_planted_case_or_the_clean_run(name):
    known = planted_cases()
    assert "E12:r0070_multi_patient" in known and "E12:modifier_count_mismatch" in known   # the reader works
    assert "E12:no_such_case" not in known
    assert "E12b:two_patients_both_medicare" in known and "E02:side_swapped" in known and "E12b:no_such_case" not in known
    tests = RULES[name]["tests"]
    for case in tests["positive"]:
        if case.startswith("test:"):
            # A case that is a test of its own: the file is there and holds a test of that name (round 4).
            path, _, func = case[5:].partition("::")
            assert (ROOT / path).is_file() and f"def {func}(" in (ROOT / path).read_text(encoding="utf-8"), f"{name}: {case} is not a test"
            continue
        assert case in known, f"{name}: {case} is not a planted case in docs/error-catalog.md or in src/review/plants"
    for case in tests["negative"]:
        assert case == "clean-run" or case.startswith("case:"), f"{name}: a negative case is the clean run or a written case"


@pytest.mark.parametrize("name", sorted(RULES))
def test_a_rule_that_lacks_something_says_why(name):
    rule = RULES[name]
    lacks = rule["check"] is None or not rule["sources"] or not rule["tests"]["positive"] or not rule["tests"]["negative"]
    if lacks:
        assert rule["status"] != "active"
        assert rule.get("open_items"), f"{name} lacks a check, a source or a test and does not say why"


def test_an_active_rule_passed_all_three_gates():
    """Round 4: the source was read on or after 27 December 2026, the check is a check of the billing review that names
    this rule, and both written cases got the right answer. No rule is active for any other reason. Since 28 December
    2026 the two cases are the pair written for the rule's current text."""
    from review import charges
    from review.checks import all_checks
    names = {("src/review/checks/" + m.__name__.rsplit(".", 1)[-1] + ".py"): m.RULE_ID for m in all_checks()} | {"src/review/charges.py": charges.RULE_ID}
    active = {k: r for k, r in RULES.items() if r["status"] == "active"}
    for name, rule in active.items():
        assert all(str(s["read_on"]) >= "2026-12-27" for s in rule["sources"]), f"{name}: a source was not read again"
        assert names.get(rule["check"]) == name, f"{name}: its check does not name it"
        cases = pair_for_the_current_text(rule)
        assert (ROOT / cases["file"]).is_file(), name
        assert cases["breaks_the_rule"]["now"] == "right" and cases["look_alike"]["now"] == "right", name
    assert not {"PAY-002", "PAY-003"} & set(active), "the payer-policy rules stay drafts"
    assert len(active) == 17, "fourteen since round 4, and PXR-001, PXR-007 and PXR-013 since 28 December 2026"
    # The gate can fail: an active rule with one wrong case does not meet the schema.
    for rule in active.values():
        bad = copy.deepcopy(rule)
        pair_for_the_current_text(bad)["look_alike"]["now"] = "wrong"
        assert errors(bad)


def test_every_check_of_the_billing_review_names_a_rule_that_names_it_back():
    from review import charges
    from review.checks import all_checks
    for m in all_checks():
        rule = RULES[m.RULE_ID]
        assert rule["check"] == "src/review/checks/" + m.__name__.rsplit(".", 1)[-1] + ".py", m.KEY
    assert RULES[charges.RULE_ID]["check"] == "src/review/charges.py"
    ids = [m.RULE_ID for m in all_checks()] + [charges.RULE_ID]
    assert len(ids) == len(set(ids)), "one rule for each check"


def test_the_checks_file_is_current():
    import subprocess
    import sys as _sys
    out = subprocess.run([_sys.executable, str(ROOT / "scripts" / "write_rulebook_checks.py"), "--print"], capture_output=True, text=True, encoding="utf-8", check=True).stdout
    assert out == (BOOK / "CHECKS.md").read_text(encoding="utf-8"), "run scripts/write_rulebook_checks.py"


@pytest.mark.parametrize("name", sorted(RULES))
def test_dates_make_sense(name):
    rule = RULES[name]
    start = date.fromisoformat(rule["effective_from"])
    if rule["effective_to"] is not None:
        assert date.fromisoformat(rule["effective_to"]) >= start
    if rule["status"] == "retired":
        assert rule["effective_to"] is not None, "a retired rule says when it stopped applying"
    for s in rule["sources"]:
        assert date.fromisoformat(s["read_on"]) <= date.today()
    for line in rule["changelog"]:
        assert date.fromisoformat(line["date"]) <= date.today()


@pytest.mark.parametrize("name", sorted(RULES))
def test_a_rule_never_accuses(name):
    assert ACCUSING.search("it looks like fraud")               # the control
    text = yaml.safe_dump({k: RULES[name][k] for k in ("title", "plain_language")})
    assert not ACCUSING.search(text), f"{name} uses a word a rule may not use about a claim"


@pytest.mark.parametrize("name", sorted(RULES))
def test_related_rules_exist(name):
    for other in RULES[name].get("related", []):
        assert other in RULES, f"{name} names {other}, which is not a rule"


def test_the_version_file_and_the_changelog_agree():
    version = (BOOK / "VERSION").read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    assert f"## {version}" in (BOOK / "CHANGELOG.md").read_text(encoding="utf-8")
    assert all(tuple(map(int, r["version"].split("."))) <= tuple(map(int, version.split("."))) for r in RULES.values())


def test_every_left_out_rule_is_listed_as_open():
    open_text = (BOOK / "OPEN.md").read_text(encoding="utf-8")
    planned = [f"PXR-{n:03d}" for n in range(1, 12)]
    for rid in planned:
        assert (rid in RULES) != (f"| {rid} |" in open_text), f"{rid} must be a rule file or a row in OPEN.md, and not both"


def _in_ranges(code: str, ranges: list[str]) -> bool:
    for r in ranges:
        lo, _, hi = r.partition("-")
        if int(lo) <= int(code) <= int(hi or lo):
            return True
    return False


def test_each_code_list_is_well_formed_and_cites_its_source():
    lists = sorted((BOOK / "lists").glob("*.yaml"))
    assert lists, "no code list found"
    source_schema = SCHEMA["properties"]["sources"]["items"]
    for path in lists:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert not list(Draft202012Validator(source_schema, format_checker=FormatChecker()).iter_errors(doc["source"])), path.name
        for r in doc["code_ranges"]:
            assert re.fullmatch(r"\d{5}(-\d{5})?", r), f"{path.name}: {r!r} is not a code or a range"
            lo, _, hi = r.partition("-")
            assert not hi or int(lo) < int(hi)
        assert any(str(path.relative_to(ROOT).as_posix()) in rule["inputs"] for rule in RULES.values()), f"no rule reads {path.name}"
    je = yaml.safe_load((BOOK / "lists" / "pxr-payable-codes-JE.yaml").read_text(encoding="utf-8"))["code_ranges"]
    assert _in_ranges("71045", je) and _in_ranges("73562", je) and _in_ranges("74018", je)   # codes the page lists
    assert not _in_ranges("71250", je) and not _in_ranges("93000", je)                       # codes it does not

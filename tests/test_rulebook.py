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
    """Every seeded case the error catalog names, as 'E12:r0070_multi_patient'."""
    out: set[str] = set()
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


def test_an_active_rule_needs_a_check_a_source_and_both_kinds_of_test():
    active = copy.deepcopy(RULES["PXR-001"]) | {"status": "active"}
    assert errors(active) == []                                 # the control: PXR-001 has all three
    for breakage in (
        lambda r: r.update(check=None),
        lambda r: r.update(sources=[]),
        lambda r: r["tests"].update(positive=[]),
        lambda r: r["tests"].update(negative=[]),
    ):
        bad = copy.deepcopy(active)
        breakage(bad)
        assert errors(bad), "an active rule passed without a check, a source or a test"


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
    tests = RULES[name]["tests"]
    for case in tests["positive"]:
        assert case in known, f"{name}: {case} is not a planted case in docs/error-catalog.md"
    for case in tests["negative"]:
        assert case == "clean-run", f"{name}: the only negative case so far is the clean run"


@pytest.mark.parametrize("name", sorted(RULES))
def test_a_rule_that_lacks_something_says_why(name):
    rule = RULES[name]
    lacks = rule["check"] is None or not rule["sources"] or not rule["tests"]["positive"] or not rule["tests"]["negative"]
    if lacks:
        assert rule["status"] != "active"
        assert rule.get("open_items"), f"{name} lacks a check, a source or a test and does not say why"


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

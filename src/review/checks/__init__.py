"""The checks of the billing review. Each module is one check.

A module has: KEY (unique), CATALOG (its number in docs/error-catalog.md),
GROUP, ORDER, TITLE, RULE, SOURCE, UNIT and run(month, prices, settings).
Modules are found by name, so adding a check adds a file and nothing else.
These checks are kept out of the dbt audit: they live here, not in
dbt/tests/audit, and run_all.py never imports this package.
"""
from __future__ import annotations

import importlib
import pkgutil

from ..findings import CheckResult, Finding


def all_checks() -> list:
    mods = [importlib.import_module(f"{__name__}.{m.name}") for m in pkgutil.iter_modules(__path__) if m.name.startswith("e")]
    return sorted(mods, key=lambda m: (m.GROUP, m.ORDER))


def rule_ids() -> dict[str, str]:
    """check -> the number of its rule in the rulebook (rulebook/rules). Every check names one."""
    return {m.KEY: m.RULE_ID for m in all_checks()}


class CheckFailed(RuntimeError):
    """One check stopped with an error. That is a fault on our side, never the client's."""

    def __init__(self, key: str, title: str):
        super().__init__(f"check {key} stopped with an error")
        self.key, self.title = key, title


class FindingTwice(AssertionError):
    """Two findings have the same key. The checks are written for files that fit together; this happens when they don't.

    It is not a fault of one check, and it is not our side: the run asks about the files (review/run.py).
    """

    def __init__(self, checks: list[str]):
        super().__init__("a finding was listed twice")
        self.checks = checks


def run_all(month, prices, settings) -> tuple[list[CheckResult], list[Finding]]:
    results: list[CheckResult] = []
    findings: list[Finding] = []
    for mod in all_checks():
        try:
            found, read = mod.run(month, prices, settings)
        except Exception as e:
            raise CheckFailed(mod.KEY, mod.TITLE) from e
        found.sort(key=lambda f: (f.day.isoformat() if f.day else "", f.subject))
        results.append(CheckResult(mod.KEY, mod.TITLE, mod.GROUP, read, mod.UNIT, found))
        findings.extend(found)
    seen: set[str] = set()
    twice = sorted({f.check for f in findings if f.key in seen or seen.add(f.key)})
    if twice:
        raise FindingTwice(twice)
    for i, f in enumerate(findings, 1):
        f.number = i
    return results, findings

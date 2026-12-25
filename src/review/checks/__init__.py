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


class CheckFailed(RuntimeError):
    """One check stopped with an error. That is a fault on our side, never the client's."""

    def __init__(self, key: str, title: str):
        super().__init__(f"check {key} stopped with an error")
        self.key, self.title = key, title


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
    keys = [f.key for f in findings]
    assert len(keys) == len(set(keys)), "a finding was listed twice"
    for i, f in enumerate(findings, 1):
        f.number = i
    return results, findings

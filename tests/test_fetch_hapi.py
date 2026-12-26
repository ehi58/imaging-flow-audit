"""The download script for the HL7 checker: it says what it got, tries once more, and never skips the check.

A stand-in for curl is put first on the path. Nothing is downloaded in this test.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "hl7-validate" / "fetch_hapi.sh"
NAMES = [f"{a}-2.6.0.jar" for a in ("hapi-base", "hapi-structures-v28", "hapi-structures-v281", "hapi-structures-v251")] + ["slf4j-api-1.7.36.jar", "slf4j-simple-1.7.36.jar"]


def bash() -> str | None:
    if sys.platform == "win32":      # "bash" alone may be the one of WSL, which sees other paths
        git = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
        return str(git) if git.is_file() else None
    return shutil.which("bash")


pytestmark = pytest.mark.skipif(bash() is None, reason="needs bash")

CURL = """#!/usr/bin/env bash
# A stand-in for curl. The first $BAD_CALLS calls give an error page. Later calls give the right file.
while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift 2 ;; *) url="$1"; shift ;; esac; done
n=$(cat "$CALLS" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$CALLS"
if [ "$n" -le "$BAD_CALLS" ]; then printf '<html><body>503 Service Unavailable</body></html>' > "$out"; else printf 'PK-made-up-jar %s' "$(basename "$out")" > "$out"; fi
"""


def good(name: str) -> bytes:
    return f"PK-made-up-jar {name}".encode()


def run(tmp: Path, bad_calls: int) -> subprocess.CompletedProcess:
    fake = tmp / "bin"
    fake.mkdir(exist_ok=True)
    (fake / "curl").write_bytes(CURL.encode())
    (fake / "curl").chmod(0o755)
    sums = tmp / "SHA256SUMS"
    sums.write_bytes("".join(f"{hashlib.sha256(good(n)).hexdigest()}  {n}\n" for n in NAMES).encode())
    env = dict(os.environ, HAPI_DIR=(tmp / "jars").as_posix(), HAPI_SUMS=sums.as_posix(), HAPI_WAIT_S="0", HAPI_NO_COMPILE="1", BAD_CALLS=str(bad_calls), CALLS=(tmp / "calls").as_posix())
    cmd = f'export PATH="$(cd "$1" && pwd):$PATH"; exec bash "$2"'
    return subprocess.run([bash(), "-c", cmd, "x", fake.as_posix(), SCRIPT.as_posix()], env=env, capture_output=True, text=True, cwd=str(ROOT))


def test_a_good_download_prints_each_files_size_and_kind_and_passes(tmp_path):
    r = run(tmp_path, 0)
    assert r.returncode == 0, r.stdout + r.stderr
    for n in NAMES:
        line = next(l for l in r.stdout.splitlines() if l.strip().startswith(n))
        assert f"{len(good(n))} bytes" in line and "zip archive (a jar)" in line
    assert "Trying once more" not in r.stdout and r.stdout.strip().endswith("HAPI validator ready")
    assert (tmp_path / "calls").read_text().strip() == "6"


def test_a_failed_download_is_shown_as_what_it_is_and_tried_once_more(tmp_path):
    r = run(tmp_path, 2)
    assert r.returncode == 0, r.stdout + r.stderr
    first = r.stdout.split("What was fetched the second time:")[0]
    bad = [l for l in first.splitlines() if l.startswith("  ") and l.strip().startswith(tuple(NAMES[:2]))]
    assert len(bad) == 2 and all("49 bytes" in l and "zip archive" not in l for l in bad)
    assert "A checksum differs. Trying once more in 0 seconds." in r.stdout
    assert (tmp_path / "calls").read_text().strip() == "8", "only the two files that differed are fetched again"
    assert all((tmp_path / "jars" / n).read_bytes() == good(n) for n in NAMES)


def test_a_second_mismatch_stops_the_job(tmp_path):
    r = run(tmp_path, 99)
    assert r.returncode != 0
    assert "A second mismatch. The job stops here." in r.stderr and "HAPI validator ready" not in r.stdout
    assert (tmp_path / "calls").read_text().strip() == "12"


def test_the_script_has_no_way_to_leave_out_the_check():
    text = SCRIPT.read_text(encoding="utf-8")
    assert text.count("check; then") == 2 and "exit 1" in text
    assert not any(word in text for word in ("--ignore-missing", "|| true", "SKIP"))
    assert "sleep \"$WAIT_S\"" in text and 'WAIT_S="${HAPI_WAIT_S:-30}"' in text

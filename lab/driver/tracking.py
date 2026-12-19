"""Is Java native memory tracking on in the lab's engine?

The engine diagnosis starts the engine with tracking on. Tracking costs the engine some speed and a few MiB,
so a soak or a connection test on that engine is not the test that was meant. lab\\soak.ps1, lab\\test.ps1 and
the soak driver call this first and refuse to start unless the answer is "off".

It reads the engine itself, not a note left by the start script: the Java process's command line, and the
container's environment for the variables Java reads its options from. If the engine cannot be read, the
answer is "unknown", and the callers refuse on that too.

    python lab\\driver\\tracking.py      exit 0 off, 2 on, 3 unknown
"""
from __future__ import annotations

import re
import subprocess
import sys

ENGINE_CONTAINER = "imaging-lab-oie-1"
OPTION_VARIABLES = ("VMOPTIONS", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "JAVA_OPTS", "_JAVA_OPTIONS")
_FLAG = re.compile(r"-XX:NativeMemoryTracking=(\w+)")


def options_turn_tracking_on(text: str) -> bool:
    """True when Java options in the text turn tracking on. Pure, so it is unit-tested.
    Java takes the last value given. Any value but "off" is on (Java knows summary and detail)."""
    values = _FLAG.findall(text or "")
    return bool(values) and values[-1].lower() != "off"


def state(command_line: str | None, environment: list[str] | None) -> dict:
    """The answer from what was read. Pure, so it is unit-tested. None means that reading failed."""
    if command_line is None or environment is None or "java" not in command_line:
        return {"tracking": "unknown", "why": "the engine's Java process or its container could not be read. Is the lab up?"}
    if options_turn_tracking_on(command_line):
        return {"tracking": "on", "why": "the engine's Java command line turns tracking on"}
    for entry in environment:
        name, _, value = entry.partition("=")
        if name in OPTION_VARIABLES and options_turn_tracking_on(value):
            return {"tracking": "on", "why": f"the engine container's {name} turns tracking on"}
    return {"tracking": "off", "why": "no tracking option on the engine's Java command line or in its container's Java variables"}


def engine_tracking(container: str = ENGINE_CONTAINER) -> dict:
    """Read the engine and answer. Reads only."""
    command_line = environment = None
    try:
        # By process name, not command line: the shell that runs this has the words in its own command line.
        script = 'for p in /proc/[0-9]*; do if [ "$(cat $p/comm 2>/dev/null)" = java ]; then tr "\\0" " " < $p/cmdline; echo; fi; done'
        r = subprocess.run(["docker", "exec", container, "sh", "-c", script], capture_output=True, text=True, timeout=30)
        if r.returncode == 0 and r.stdout.strip():
            command_line = r.stdout
        r = subprocess.run(["docker", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", container], capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            environment = r.stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        pass
    return state(command_line, environment)


REFUSAL = {"on": "The engine has Java native memory tracking on (it was started for the diagnosis). This run is not started on it. Run lab\\down.ps1 -Wipe, then lab\\up.ps1.",
           "unknown": "Could not read whether the engine has native memory tracking on, so this run is not started. Is the lab up? Start it with lab\\up.ps1."}


def main() -> int:
    s = engine_tracking()
    print(f"Native memory tracking in the engine: {s['tracking']} ({s['why']}).")
    if s["tracking"] != "off":
        print(REFUSAL[s["tracking"]])
    return {"off": 0, "on": 2}.get(s["tracking"], 3)


if __name__ == "__main__":
    sys.exit(main())

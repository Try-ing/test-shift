"""Generate synthetic reactor pairs in a temporary directory. No input files needed."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from testshift import inspect

# Labels are stable test identities. F/E/P/S mean failure/error/pass/skipped.
STATES = {"F": "failure", "E": "error", "P": "pass", "S": "skipped"}
SCENARIOS = {
    "carry":    ("FPPP", "FPPP"),  # one failure, same identity
    "swap":     ("FPPP", "PFPP"),  # same numbers, another identity
    "added":    ("FPPP", "FPPPE"),
    "removed":  ("FPPP", "-PPPP"),
    "silenced": ("FPPP", "SPPP"),
    "changed":  ("FPPP", "EPPP"),
    "repair":   ("FPPP", "PPPP"),
    "invalid":  ("FPPP", "FPPP"),  # contradicted header
}


def report(root: Path, states: str, module="ledger", *, wrong=False) -> Path:
    directory = root / module / "target" / "surefire-reports"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "TEST-Example.xml"
    c = Counter(states.replace("-", ""))
    suite = ET.Element("testsuite", name="Example", tests=str(sum(c.values()) + int(wrong)),
                       failures=str(c["F"]), errors=str(c["E"]), skipped=str(c["S"]))
    for index, state in enumerate(states):
        if state == "-":
            continue
        case = ET.SubElement(suite, "testcase", classname="Example", name=f"test{index}")
        if state != "P":
            ET.SubElement(case, STATES[state])
    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)
    return path


def demo() -> dict:
    rows = {}
    with TemporaryDirectory() as folder:
        for label, (old, new) in SCENARIOS.items():
            base = Path(folder) / label
            report(base / "before", old)
            report(base / "after", new, wrong=label == "invalid")
            rows[label] = inspect(base / "before", base / "after")
    return rows


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2, sort_keys=True))

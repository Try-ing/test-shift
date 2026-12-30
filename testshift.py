"""Compare trusted Maven Surefire report trees. Stdlib only, Python 3.10+."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

Key = tuple[str, str, str, str]
Run = dict[Key, str]
BAD = {"failure", "error"}
STATES = ("pass", "failure", "error", "skipped")
ACTIONS = {"DELTA_OK": 0, "REGRESSION": 1, "REVIEW": 2, "INVALID": 3}
MAX_BYTES = 16 * 1024 * 1024


class ReportError(ValueError):
    """Only fixed labels are passed here. Raw parser errors can contain names."""


def load(root: Path) -> Run:
    """Keys are relative to the reactor root, independent of the checkout name."""
    if not root.is_dir():
        raise ReportError("missingtree")
    run: Run = {}
    reports = sorted(root.glob("**/target/surefire-reports/TEST-*.xml"))
    if not reports:
        raise ReportError("noreports")
    for path in reports:
        module = path.parents[2].relative_to(root).as_posix()
        if path.is_symlink() or path.stat().st_size > MAX_BYTES:
            raise ReportError("unsupportedfile")
        data = path.read_bytes()
        # Accept the UTF-8 Surefire subset only. No DTDs or entity declarations.
        if b"\0" in data or b"<!DOCTYPE" in data or b"<!ENTITY" in data:
            raise ReportError("unsupportedfile")
        try:
            xml = ET.fromstring(data.decode("utf-8-sig"))
        except (ET.ParseError, UnicodeError, ValueError):
            raise ReportError("malformedxml") from None
        suite = xml.get("name", "")
        if xml.tag != "testsuite" or not suite.strip():
            raise ReportError("unknownsuite")
        totals: Counter[str] = Counter()
        for case in xml:
            if case.tag in {"properties", "system-out", "system-err"}:
                continue
            if case.tag != "testcase":
                raise ReportError("unknownsuite")
            key = (module, suite, case.get("classname", ""), case.get("name", ""))
            if not all(part.strip() for part in key):
                raise ReportError("missingid")
            if key in run:
                raise ReportError("ambiguousid")
            if "status" in case.attrib or "result" in case.attrib:
                raise ReportError("unsupportedstatus")
            tags = [node.tag for node in case if node.tag not in
                    {"system-out", "system-err", "properties"}]
            if len(tags) > 1 or any(t not in STATES[1:] for t in tags):
                raise ReportError("unsupportedstatus")
            state = tags[0] if tags else "pass"
            totals[state] += 1
            run[key] = state
        expected = {"tests": sum(totals.values()), "errors": totals["error"],
                    "failures": totals["failure"], "skipped": totals["skipped"]}
        if any(str(n) != xml.get(field) for field, n in expected.items()):
            raise ReportError("countmismatch")
    if not run:
        raise ReportError("emptyrun")
    return run


def classify(old: str, new: str) -> str:
    # Missing evidence and newly unexecuted cases never count as a repair.
    if new == "absent":
        return "lostcase"
    if new == "skipped" and old != new:
        return "nowunrun"
    if new in BAD:
        if old not in BAD:
            return "newbreak"
        return "stillred" if old == new else "kindchange"
    if old in BAD:
        return "recovered"
    if old == "absent":
        return "addedpass"
    if old == "skipped" and new == "pass":
        return "resumed"
    return "unchanged"


def tally(run: Run) -> dict[str, int]:
    counts = Counter(run.values())
    return dict(total=len(run), **{state: counts[state] for state in STATES})


def bounds(left: dict, right: dict, shared: int) -> dict[str, int]:
    """Tight interval for new bad cases if only totals and roster overlap survived."""
    old_bad = sum(left[s] for s in BAD)
    new_bad = sum(right[s] for s in BAD)
    union = left["total"] + right["total"] - shared
    most_overlap = min(old_bad, new_bad, shared)
    least_overlap = max(0, old_bad + new_bad - union)
    return {"shared": shared, "min": new_bad - most_overlap,
            "max": new_bad - least_overlap}


def compare(before: Run, after: Run, *, explain=False) -> dict:
    """One edge per identity, one reason per edge. Summary contains no test IDs."""
    transitions: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    details = []
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key, "absent"), after.get(key, "absent")
        reason = classify(old, new)
        transitions[f"{old}>{new}"] += 1
        reasons[reason] += 1
        if explain and reason != "unchanged":
            details.append(dict(identity=key, before=old, after=new, reason=reason))
    left, right = tally(before), tally(after)
    if reasons["newbreak"]:
        action = "REGRESSION"
        equal = sum(left[s] for s in BAD) == sum(right[s] for s in BAD)
        topic = "maskedbreak" if equal else "newbreak"
    elif any(reasons[k] for k in ("lostcase", "nowunrun", "kindchange", "stillred")):
        action = "REVIEW"
        topic = next(k for k in ("lostcase", "nowunrun", "kindchange", "stillred")
                     if reasons[k])
    else:
        action, topic = "DELTA_OK", "deltaok"
    interval = bounds(left, right, len(before.keys() & after.keys()))
    result = dict(schema=1, before=left, after=right, transitions=dict(transitions),
                  fromTotals=interval, observedNewBreaks=reasons["newbreak"],
                  counts=dict(reasons), action=action, topic=topic)
    if explain:
        result["localDetails"] = details
    return result


def inspect(before: Path, after: Path, *, explain=False) -> dict:
    try:
        return compare(load(before), load(after), explain=explain)
    except (ReportError, OSError) as exc:
        label = str(exc) if isinstance(exc, ReportError) else "readerror"
        return dict(schema=1, action="INVALID", topic="invalidinput", reason=label)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="baseline reactor root")
    parser.add_argument("after", type=Path, help="candidate reactor root")
    parser.add_argument("--explain-local", action="store_true",
                        help="include case names and module paths, keep output private")
    args = parser.parse_args()
    result = inspect(args.before, args.after, explain=args.explain_local)
    print(json.dumps(result, indent=2, sort_keys=True))
    return ACTIONS[result["action"]]


if __name__ == "__main__":
    sys.exit(main())

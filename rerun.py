"""Verify the original Test Shift lookup, then review two fresh Surefire reruns."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from proof import Sandbox, load_case, require
from testshift import BAD, Run, classify, compare, load

EXECUTED = BAD | {"pass"}


def outcomes(original: tuple[Run, Run], reruns: tuple[Run, Run]) -> dict:
    """One row per original new break. A narrow rerun may omit unrelated tests."""
    before, after = original
    counts: Counter[str] = Counter()
    observed = repeated = 0
    for key, new in after.items():
        old = before.get(key, "absent")
        if classify(old, new) != "newbreak":
            continue
        left, right = (run.get(key, "absent") for run in reruns)
        counts[f"{old}>{new} / {left}>{right}"] += 1
        if left in EXECUTED and right in EXECUTED:
            observed += 1
        if old == left == "pass" and new == right:
            repeated += 1
    require(bool(counts), "No new breaks to revisit")
    return dict(targets=counts.total(), bothRerunsExecuted=observed,
                exactRepeats=repeated, patterns=dict(sorted(counts.items())))


def review(roots: list[Path], folder: Path) -> dict:
    # Catch accidental reuse of an original directory in place of its rerun.
    resolved = {path.resolve() for path in roots}
    require(len(resolved) == 4 and all(resolved.isdisjoint(p.parents) for p in resolved),
            "Use four separate report trees")
    before, after, old_rerun, new_rerun = map(load, roots)
    original = before, after
    row = compare(*original)
    require(row["topic"] in ("newbreak", "maskedbreak"), "Expected a new break")
    receipt = load_case(folder, original)
    with TemporaryDirectory(prefix="test-shift-review-") as home:
        sandbox = Sandbox(Path(home).resolve())
        sandbox.copy_saved()
        checked = sandbox.home / "lookup.json"
        checked.write_bytes(receipt)
        proof = sandbox.check(checked, row["topic"])
    return dict(comparison=row, originalLookup=proof,
                rerun=outcomes(original, (old_rerun, new_rerun)))


def demo(root: Path) -> dict:
    from examples import report
    from pairing import run

    before, after, job = root / "before", root / "after", root / "job"
    report(before, "FPPP")
    report(after, "PFPP")
    initial = run("explain", before, after, "--case-dir", job)
    # With the original lookup fixed, change only the fresh evidence.
    samples = {}
    for label, left, right in (("same", "FPPP", "PFPP"), ("other", "FPPP", "PPFP"),
                               ("narrow", "-P--", "-F--"), ("omitted", "--P-", "--F-")):
        a, b = root / label / "a", root / label / "b"
        report(a, left)
        report(b, right)
        result = review([before, after, a, b], job)
        require(result["originalLookup"]["verify"] == initial["verify"], "Lookup changed")
        stats = result["rerun"]
        require(stats["targets"] == 1 and stats["bothRerunsExecuted"] == int(label != "omitted")
                and stats["exactRepeats"] == int(label in ("same", "narrow")),
                "Unexpected follow-up result")
        samples[label] = stats
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", nargs="*", type=Path, metavar="ROOT")
    opts = parser.add_mutually_exclusive_group(required=True)
    opts.add_argument("--demo", action="store_true", help="run four synthetic follow-ups")
    opts.add_argument("--case-dir", type=Path, help="private record from proof.py explain")
    args = parser.parse_args()
    if args.demo:
        if args.roots:
            parser.error("--demo takes no paths")
        with TemporaryDirectory(prefix="test-shift-demo-") as tmp:
            data = demo(Path(tmp))
    else:
        if len(args.roots) != 4:
            parser.error("supply BEFORE AFTER RERUN_BEFORE RERUN_AFTER")
        try:
            data = review(args.roots, args.case_dir)
        except (ValueError, OSError, RuntimeError, KeyError, TypeError,
                subprocess.TimeoutExpired):
            raise SystemExit("Check the original pair, receipt, new breaks and rerun inputs.") from None
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()

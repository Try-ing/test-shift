"""Run a three-by-three comparison through the public CLI, including Knolo MCP."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from examples import report
from proof import save_case
from testshift import load

PROOF = Path(__file__).resolve().with_name("proof.py")


def run(*args, reject=None):
    proc = subprocess.run([sys.executable, PROOF, *args], encoding="utf-8",
                          capture_output=True, timeout=150)
    if reject is not None:
        if proc.returncode != 1 or proc.stdout or reject not in proc.stderr:
            raise AssertionError("Unexpected result in the negative control")
        return
    if proc.returncode:
        raise RuntimeError(proc.stderr)
    data = json.loads(proc.stdout)
    if not data["verify"]["ok"] or data["comparison"]["topic"] != "maskedbreak":
        raise AssertionError("Expected verified maskedbreak guidance")
    return data


def demo(root):
    before = root / "before"
    report(before, "FPPP")
    jobs = []
    for label, states in [("B", "PFPP"), ("C", "PPFP"), ("D", "PPPF")]:
        after = root / label
        archive = root / "local" / label
        report(after, states)
        proof = run("explain", before, after, "--case-dir", archive)
        jobs.append((after, archive, proof["comparison"]))
    if any(row != jobs[0][2] for _, _, row in jobs):
        raise AssertionError("The three public summaries should be identical")

    print("rows = new failing test, columns = saved job")
    print("       portable B C D    private B C D")
    topics = pairs = 0
    for after, _, _ in jobs:
        private = []
        for _, archive, _ in jobs:
            run("match", before, after, "--receipt", archive / "receipt.json")
            topics += 1
            same = after.name == archive.name
            result = run("match", before, after, "--case-dir", archive,
                         reject=None if same else "Rejected receipt or comparison")
            if same and result.get("scope") != "pair":
                raise AssertionError("Missing private check")
            pairs += result is not None
            private.append("Y" if result is not None else "-")
        print(f"   {after.name}            Y Y Y            {' '.join(private)}")

    # Also exercise the CLI with existing and invalid inputs.
    after, archive, _ = jobs[0]
    original = (archive / "receipt.json").read_bytes()
    run("explain", before, after, "--case-dir", archive, reject="Existing files preserved")
    if (archive / "receipt.json").read_bytes() != original:
        raise AssertionError("Existing receipt changed")
    broken = root / "invalid"
    report(broken, "PFPP", wrong=True)
    run("match", before, broken, "--case-dir", archive, reject="two valid report trees")
    # A byte change fails the private check, even when the JSON value is equal.
    (archive / "receipt.json").write_bytes(original + b"\n")
    run("match", before, after, "--case-dir", archive, reject="Rejected receipt or comparison")
    # A locally consistent record still has to pass Knolo's independent checks.
    wrong = root / "other"
    carry = PROOF.with_name("proof") / "stillred.json"
    save_case(wrong, (load(before), load(after)), carry.read_bytes())
    run("match", before, after, "--case-dir", wrong, reject="Rejected receipt or comparison")
    print(f"{topics} topic matches, {pairs} pair matches, {topics - pairs} cross-job receipts rejected")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="test-shift-demo-") as tmp:
        demo(Path(tmp))

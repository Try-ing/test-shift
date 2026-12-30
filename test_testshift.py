import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from examples import demo, report
from testshift import ACTIONS, bounds, classify, inspect, load, ReportError


class TestDecisions(unittest.TestCase):
    def test_same_totals_different_verdicts(self):
        runs = demo()
        left, right = runs["carry"], runs["swap"]
        for field in ("before", "after", "fromTotals"):
            self.assertEqual(left[field], right[field])
        self.assertEqual(left["observedNewBreaks"], 0)
        self.assertEqual(right["observedNewBreaks"], 1)
        self.assertEqual(right["counts"], {"recovered": 1, "newbreak": 1, "unchanged": 2})
        self.assertEqual((left["action"], right["action"]), ("REVIEW", "REGRESSION"))

    def test_all_public_scenarios(self):
        expected = {"carry": ("REVIEW", "stillred"), "swap": ("REGRESSION", "maskedbreak"),
                    "added": ("REGRESSION", "newbreak"), "removed": ("REVIEW", "lostcase"),
                    "silenced": ("REVIEW", "nowunrun"), "changed": ("REVIEW", "kindchange"),
                    "repair": ("DELTA_OK", "deltaok"), "invalid": ("INVALID", "invalidinput")}
        for label, entry in demo().items():
            self.assertEqual((entry["action"], entry["topic"]), expected[label])
            if "transitions" in entry:
                self.assertEqual(sum(entry["counts"].values()), sum(entry["transitions"].values()))

    def test_every_edge(self):
        # Rows/columns: absent, pass, skipped, failure, error.
        order = ["absent", "pass", "skipped", "failure", "error"]
        grid = [
            "- addedpass nowunrun newbreak newbreak",
            "lostcase unchanged nowunrun newbreak newbreak",
            "lostcase resumed unchanged newbreak newbreak",
            "lostcase recovered nowunrun stillred kindchange",
            "lostcase recovered nowunrun kindchange stillred",
        ]
        for row, old in zip(grid, order):
            for reason, new in zip(row.split(), order):
                if reason != "-":
                    self.assertEqual(classify(old, new), reason, (old, new))

    def test_bounds_are_tight_by_exhaustion(self):
        # Independently choose every failure subset on each side for rosters of
        # sizes 1 to 5, including different and completely disjoint rosters.
        def subsets(ids):
            for choices in itertools.product([False, True], repeat=len(ids)):
                yield set(itertools.compress(ids, choices))

        for m, n in itertools.product(range(1, 6), repeat=2):
            for shared in range(min(m, n) + 1):
                left, right = range(m), range(m - shared, m - shared + n)
                outcomes = {}
                for a, b in itertools.product(subsets(left), subsets(right)):
                    outcomes.setdefault((len(a), len(b)), set()).add(len(b - a))
                for (a, b), observed in outcomes.items():
                    calc = bounds({"total": m, "failure": a, "error": 0},
                                  {"total": n, "failure": b, "error": 0}, shared)
                    self.assertEqual(observed, set(range(calc["min"], calc["max"] + 1)),
                                     (m, n, shared, a, b))


class TestSurefire(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.before, self.after = Path(tmp.name) / "a", Path(tmp.name) / "b"
        self.one = report(self.before, "FP")
        self.two = report(self.after, "PF")

    def test_two_modules_do_not_collide(self):
        report(self.before, "PF", module="ui")
        report(self.after, "FP", module="ui")
        result = inspect(self.before, self.after)
        self.assertEqual(result["counts"], {"newbreak": 2, "recovered": 2})

    def test_different_rosters_and_worst_action_wins(self):
        report(self.after, "-FE")
        result = inspect(self.before, self.after)
        self.assertEqual(result["fromTotals"], {"min": 1, "max": 2, "shared": 1})
        self.assertEqual(result["counts"], {"newbreak": 2, "lostcase": 1})
        self.assertEqual(result["action"], "REGRESSION")

    def test_duplicate_identity_is_ambiguous(self):
        self.two.with_name("TEST-another.xml").write_bytes(self.two.read_bytes())
        self.assertEqual(inspect(self.before, self.after)["reason"], "ambiguousid")

    def test_retries_and_bad_headers_are_not_silent_passes(self):
        src = self.two.read_text(encoding="utf-8")
        for needle, replacement, reason in [
            ("<failure", "<flakyFailure", "unsupportedstatus"),
            ('name="test0"', 'name=""', "missingid"),
            ('skipped="0"', 'skipped="1"', "countmismatch"),
            ('classname="Example"', 'status="disabled" classname="Example"', "unsupportedstatus"),
            ("<testcase ", "<other ", "unknownsuite"),
            ("<testsuite ", "<!DOCTYPE testsuite><testsuite ", "unsupportedfile"),
        ]:
            self.two.write_text(src.replace(needle, replacement, 1), encoding="utf-8")
            self.assertEqual(inspect(self.before, self.after)["reason"], reason)
        self.two.write_text("broken", encoding="utf-8")
        self.assertEqual(inspect(self.before, self.after)["reason"], "malformedxml")

    def test_missing_and_empty(self):
        with self.assertRaisesRegex(ReportError, "missingtree"):
            load(self.after / "unknown")
        self.two.unlink()
        self.assertEqual(inspect(self.before, self.after)["reason"], "noreports")
        report(self.after, "")
        self.assertEqual(inspect(self.before, self.after)["reason"], "emptyrun")

    def test_summary_uses_no_input_strings(self):
        src = self.two.read_text(encoding="utf-8").replace("test0", "名字-LOCALONLY")
        src = src.replace("</testsuite>", "<system-out>PRIVATELOG</system-out></testsuite>")
        self.two.write_text(src, encoding="utf-8")
        public = json.dumps(inspect(self.before, self.after))
        local = json.dumps(inspect(self.before, self.after, explain=True))
        for value in ("LOCALONLY", "PRIVATELOG", "Example", "ledger", str(self.before)):
            self.assertNotIn(value, public)
        self.assertIn("LOCALONLY", local)
        self.assertNotIn("PRIVATELOG", local)

    def test_exit_codes_are_machine_readable(self):
        for pattern, verdict in [("PP", "DELTA_OK"), ("PE", "REGRESSION"),
                                 ("FP", "REVIEW"), ("--", "INVALID")]:
            report(self.after, pattern)
            cmd = [sys.executable, str(Path(__file__).with_name("testshift.py")),
                   str(self.before), str(self.after)]
            proc = subprocess.run(cmd, capture_output=True, check=False)
            self.assertEqual(proc.returncode, ACTIONS[verdict])
            self.assertEqual(json.loads(proc.stdout)["action"], verdict)
            self.assertEqual(proc.stderr, b"")


if __name__ == "__main__":
    unittest.main()

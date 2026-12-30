"""Reruns are observations of the original target identities, one per new break."""
import json
from pathlib import Path
import unittest

from rerun import outcomes, review
from testshift import compare


TARGET = ("private-module", "Hidden", "Secret", "case-314")
OTHER = ("private-module", "Hidden", "Other", "case-314")
STATES = ("absent", "skipped", "pass", "failure", "error")


def one(state):
    return {} if state == "absent" else {TARGET: state}


class RerunTest(unittest.TestCase):
    def test_reused_or_nested_report_roots_rejected_before_reading(self):
        for last in ("candidate", "candidate/child", "candidate/../old"):
            paths = list(map(Path, ("old", "candidate", "old-2", last)))
            with self.assertRaisesRegex(ValueError, "separate report"):
                review(paths, Path("case"))

    def test_all_150_target_histories(self):
        for old in STATES[:3]:
            for new in STATES[3:]:
                for left in STATES:
                    for right in STATES:
                        with self.subTest(states=(old, new, left, right)):
                            result = outcomes((one(old), one(new)), (one(left), one(right)))
                            executed = min(STATES.index(left), STATES.index(right)) >= 2
                            repeated = (old, left, right) == ("pass", "pass", new)
                            self.assertEqual(result, {
                                "targets": 1, "bothRerunsExecuted": int(executed),
                                "exactRepeats": int(repeated),
                                "patterns": {f"{old}>{new} / {left}>{right}": 1},
                            })

    def test_same_summary_different_target(self):
        before = {TARGET: "pass", OTHER: "pass"}
        after = {TARGET: "failure", OTHER: "pass"}
        changed = {TARGET: "pass", OTHER: "failure"}
        self.assertEqual(compare(before, after), compare(before, changed))
        result = outcomes((before, after), (before, changed))
        self.assertEqual(result["exactRepeats"], 0)
        self.assertEqual(result["patterns"], {"pass>failure / pass>pass": 1})
        for label in TARGET:
            self.assertNotIn(label, json.dumps(result))

    def test_narrow_reruns_keep_every_target_in_the_denominator(self):
        original = ({TARGET: "pass", OTHER: "pass"}, {TARGET: "error", OTHER: "error"})
        out = outcomes(original, (one("pass"), one("error")))
        self.assertEqual(out["targets"], 2)
        self.assertEqual(out["bothRerunsExecuted"], 1)
        self.assertEqual(out["exactRepeats"], 1)
        self.assertEqual(out["patterns"]["pass>error / absent>absent"], 1)

    def test_persistent_and_recovered_do_not_count(self):
        with self.assertRaisesRegex(ValueError, "No new breaks"):
            outcomes(({TARGET: "error", OTHER: "failure"},
                      {TARGET: "failure", OTHER: "pass"}), (one("pass"), one("error")))


if __name__ == "__main__":
    unittest.main()

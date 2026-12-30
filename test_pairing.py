"""Host checks for receipts shared by different builds with the same topic."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from examples import report
from proof import load_case, save_case
from testshift import compare, load


class TestPairing(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.before = self.root / "old"
        self.after = self.root / "new"
        self.archive = self.root / "private" / "job"
        report(self.before, "FPPP", module="private-module")
        self.xml = report(self.after, "PFPP", module="private-module")
        self.runs = load(self.before), load(self.after)
        self.raw = b'{"example":"opaque test bytes"}\n'
        save_case(self.archive, self.runs, self.raw)

    def test_same_summary_different_test(self):
        report(self.after, "PPFP", module="private-module")
        other = self.runs[0], load(self.after)
        self.assertEqual(compare(*self.runs), compare(*other))
        with self.assertRaisesRegex(ValueError, "pair"):
            load_case(self.archive, other)

    def test_order_of_runs_matters(self):
        with self.assertRaisesRegex(ValueError, "pair"):
            load_case(self.archive, self.runs[::-1])

    def test_order_of_xml_cases_does_not_matter(self):
        tree = ET.parse(self.xml)
        suite = tree.getroot()
        suite[:] = reversed(suite[:])
        suite.set("time", "2.5")
        ET.SubElement(suite, "system-out").text = "local output"
        tree.write(self.xml)
        moved = self.root / "relocated"
        self.after.rename(moved)
        self.assertEqual(load_case(self.archive, (load(self.before), load(moved))), self.raw)

    def test_record_keeps_names_local(self):
        note = (self.archive / "check.json").read_text(encoding="utf-8")
        self.assertEqual(set(json.loads(note)), {"format", "pairSha256", "receiptSha256"})
        for text in ("private-module", "test0", "test1", "Example", "opaque", str(self.root)):
            self.assertNotIn(text, note)

    def test_receipt_bytes_must_match(self):
        (self.archive / "receipt.json").write_bytes(self.raw + b" ")
        with self.assertRaisesRegex(ValueError, "pair"):
            load_case(self.archive, self.runs)

    def test_missing_or_wrong_record_rejected(self):
        path = self.archive / "check.json"
        for corrupted in ("[", "null", '{"format":"future"}'):
            path.write_text(corrupted, encoding="utf-8")
            with self.assertRaises(ValueError):
                load_case(self.archive, self.runs)
        path.unlink()
        with self.assertRaises(OSError):
            load_case(self.archive, self.runs)

    def test_job_directory_is_never_reused(self):
        with self.assertRaises(FileExistsError):
            save_case(self.archive, self.runs, b"replacement")
        self.assertEqual(load_case(self.archive, self.runs), self.raw)

"""Evidence kind and supersedes (the maintainer's decision, reversed from the card's
'no fields' option): a criterion that cites evidence must say whether that evidence was
read directly or inferred; a report may name the earlier post or run it replaces.
Format only: the schema checks that the field is filled, never whether the reading is right.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "forms"))

from pydantic import ValidationError  # noqa: E402

import schema  # noqa: E402


class EvidenceKindTests(unittest.TestCase):
    def test_evidence_without_kind_is_refused(self):
        with self.assertRaises(ValidationError):
            schema.Criterion(verdict="fail", reason="r", evidence=["t.py:3"])

    def test_evidence_with_direct_or_inferred_is_accepted(self):
        for kind in ("direct", "inferred"):
            c = schema.Criterion(verdict="fail", reason="r", evidence=["t.py:3"], evidence_kind=kind)
            self.assertEqual(c.evidence_kind, kind)

    def test_no_evidence_needs_no_kind(self):
        c = schema.Criterion(verdict="pending", reason="讀不出來", pending_reasons=[schema.PendingReason(reason="guess_not_run", next_step="跑測試")])
        self.assertIsNone(c.evidence_kind)

    def test_unknown_kind_value_is_refused(self):
        with self.assertRaises(ValidationError):
            schema.Criterion(verdict="fail", reason="r", evidence=["t.py:3"], evidence_kind="guess")


class SupersedesTests(unittest.TestCase):
    def _report(self, **extra):
        return schema.ReportForm(schema_version=schema.SCHEMA_VERSION, run_mode="one_agent", by="test",
                                 answer="有問題", **extra)

    def test_supersedes_defaults_to_none(self):
        self.assertIsNone(self._report().supersedes)

    def test_supersedes_names_the_replaced_post(self):
        self.assertEqual(self._report(supersedes="7579439677").supersedes, "7579439677")


if __name__ == "__main__":
    unittest.main()

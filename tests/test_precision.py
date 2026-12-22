"""The precision bench's arithmetic, and the edits it applies.

The bench itself is minutes of runs, so what is asserted here is the part a wrong change would
break silently: the interval it reports for a zero, the reading of a gate result into broken and
recovered questions, and the guarantee that the three edits which cannot change a ranking really
do leave the indexed text alone. If one of those edits started changing the body, the precision
figure would be measuring a regression and calling it a benign edit.
"""
from __future__ import annotations

import json
import random
import shutil
import tempfile
import unittest
from pathlib import Path

from tools import precision
from trueline_gate.bm25 import tokenize
from trueline_gate.ingest import ingest


def one_result(broken: int, recovered: int, delta: float, p: float, failed: bool) -> dict:
    """A gate result with the fields the bench reads, and nothing else."""
    per = {}
    for i in range(broken):
        per[f"broke-{i}"] = {"pass": False}
    for i in range(recovered):
        per[f"recovered-{i}"] = {"pass": True}
    baseline = {f"broke-{i}": {"pass": True} for i in range(broken)}
    baseline.update({f"recovered-{i}": {"pass": False} for i in range(recovered)})
    return {
        "failed": failed,
        "failures": ["arm C: something"] if failed else [],
        "tolerance": 0.05,
        "deltas": {"C": {"before": 0.50, "after": round(0.50 + delta, 4), "delta": delta}},
        "paired": {"C": {"regressed": broken, "recovered": recovered, "p": p, "alpha": 0.05}},
        "explained_drift": [],
        "rename_note": "",
        "now": {"C": {"per": per}},
        "baseline": {"per_question": baseline},
    }


class WilsonTest(unittest.TestCase):
    def test_a_zero_is_bounded_above_and_not_at_zero(self) -> None:
        lo, hi = precision.wilson(0, 40)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.088, places=3)

    def test_the_bound_tightens_with_n(self) -> None:
        self.assertLess(precision.wilson(0, 280)[1], precision.wilson(0, 40)[1])

    def test_an_empty_sample_is_the_whole_interval(self) -> None:
        self.assertEqual(precision.wilson(0, 0), (0.0, 1.0))

    def test_a_certain_result_is_bounded_below(self) -> None:
        lo, hi = precision.wilson(40, 40)
        self.assertEqual(hi, 1.0)
        self.assertAlmostEqual(lo, 0.912, places=3)


class MeasureTest(unittest.TestCase):
    def test_broken_and_recovered_are_counted_from_the_two_sides(self) -> None:
        row = precision.measure(one_result(broken=3, recovered=1, delta=-0.01, p=0.31, failed=False))
        self.assertEqual(row["broken"], 3)
        self.assertEqual(row["flips"], 3)
        self.assertEqual(row["before"], 0.50)
        self.assertFalse(row["paired_only"])
        self.assertFalse(row["aggregate_only"])
        self.assertFalse(row["failed"])

    def test_the_aggregate_guard_is_read_on_its_own(self) -> None:
        row = precision.measure(one_result(broken=0, recovered=0, delta=-0.08, p=1.0, failed=True))
        self.assertTrue(row["aggregate_only"])
        self.assertFalse(row["paired_only"])

    def test_the_paired_guard_is_read_on_its_own(self) -> None:
        row = precision.measure(one_result(broken=6, recovered=0, delta=-0.02, p=0.016, failed=True))
        self.assertTrue(row["paired_only"])
        self.assertFalse(row["aggregate_only"])

    def test_a_lost_source_document_is_read_as_protocol(self) -> None:
        result = one_result(broken=0, recovered=0, delta=0.0, p=1.0, failed=True)
        result["failures"] = ["1 question(s) lost their source document: q-1. That is the ground truth"]
        self.assertTrue(precision.measure(result)["lost"])


class BenignEditTest(unittest.TestCase):
    """The three edits that must not touch the indexed text, and the restore between them."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="trueline-precision-test-"))
        self.notes = self.tmp / "notes"
        self.notes.mkdir()
        (self.notes / "2024-01-02 - amber anchor retention window.md").write_text(
            "---\nsynthetic: true\nsubject: amber anchor\n---\n\nThe retention window for the "
            "amber anchor project is 40. Reference ambanch0001 identifies this note.\n")
        (self.notes / "2024-02-03 - basalt beacon timeout.md").write_text(
            "---\nsynthetic: true\nsubject: basalt beacon\n---\n\nThe timeout for the basalt "
            "beacon project is 90. Reference basbea0002 identifies this note.\n")
        self.original = precision.read_all(self.notes)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def texts(self) -> list[str]:
        out = self.tmp / "corpus"
        ingest(self.notes, out)
        return sorted(d["text"] for d in
                      (json.loads(line) for line in
                       (out / "documents.jsonl").read_text().splitlines() if line.strip()))

    def tokens(self) -> list[list[str]]:
        return sorted(tokenize(t) for t in self.texts())

    def test_the_original_corpus_indexes_two_notes(self) -> None:
        self.assertEqual(len(self.texts()), 2)

    def test_rename_leaves_the_indexed_text_alone(self) -> None:
        before = self.texts()
        precision.edit_rename(self.notes, self.original)
        self.assertEqual(self.texts(), before)

    def test_frontmatter_leaves_the_indexed_text_alone(self) -> None:
        before = self.texts()
        precision.edit_frontmatter(self.notes, self.original)
        self.assertEqual(self.texts(), before)

    def test_rewrap_leaves_every_indexed_word_alone(self) -> None:
        # The text string changes: a wrapped paragraph has newlines inside it. What must not
        # change is the words, because the words are what BM25 ranks.
        before = self.tokens()
        precision.edit_rewrap(self.notes, self.original)
        self.assertEqual(self.tokens(), before)

    def test_restore_puts_the_corpus_back(self) -> None:
        precision.edit_new_notes(self.notes, self.original, docs=20, rng=random.Random(1))
        self.assertGreater(len(precision.read_all(self.notes)), len(self.original))
        precision.restore(self.notes, self.original)
        self.assertEqual(precision.read_all(self.notes), self.original)


if __name__ == "__main__":
    unittest.main()

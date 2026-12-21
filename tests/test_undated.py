"""A note with no date of its own is not evidence about recency.

A document's date is either in the document or it is unknown. The file's modification time
is a fact about the checkout, not about the note: a fresh clone changes it, and with it the
digest, so the same content would score differently on two machines that hold the same
notes. These tests pin both halves of that rule: the digest ignores mtimes, and no recency
question is built from, or answered by, a note that carries no date.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRUELINE = [sys.executable, str(ROOT / "trueline")]


def init(folder: Path, state: Path) -> subprocess.CompletedProcess:
    return subprocess.run([*TRUELINE, "--state", str(state), "init", "--folder", str(folder)],
                          cwd=ROOT, capture_output=True, text=True)


def documents(state: Path) -> list[dict]:
    return [json.loads(line) for line in
            (state / "corpus" / "documents.jsonl").read_text().splitlines() if line.strip()]


def questions(state: Path) -> list[dict]:
    return [json.loads(line) for line in
            (state / "questions.jsonl").read_text().splitlines() if line.strip()]


class UndatedDocumentTest(unittest.TestCase):
    def corpus(self, root: Path, undated_value: str | None = "60 seconds") -> Path:
        """One dated note, one note with no date of its own, both stating the same subject."""
        notes = root / "notes"
        notes.mkdir(parents=True)
        (notes / "dated.md").write_text(
            "---\ndate: 2024-01-05\n---\nThe timeout is 30 seconds on the ingest path.\n")
        extra = f"The timeout is {undated_value} on the ingest path.\n" if undated_value else ""
        (notes / "undated.md").write_text(
            extra + "The ledger reconciles nightly and the invoice is filed by the accountant.\n")
        return notes

    def test_the_checkout_time_does_not_reach_the_digest(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="trueline-mtime-"))
        notes = self.corpus(root)
        first = root / "first"
        self.assertEqual(init(notes, first).returncode, 0)
        target = notes / "undated.md"
        st = target.stat()
        os.utime(target, (st.st_atime, st.st_mtime + 86400 * 30))
        second = root / "second"
        self.assertEqual(init(notes, second).returncode, 0)
        self.assertEqual(json.loads((first / "baseline.json").read_text())["digest"],
                         json.loads((second / "baseline.json").read_text())["digest"],
                         "identical content must digest the same whatever the checkout time")
        undated = next(d for d in documents(second) if d["path"] == "undated.md")
        self.assertIsNone(undated["date"],
                          "a note with no date of its own must record no date, not the mtime")
        self.assertEqual(undated["date_confidence"], "unknown")

    def test_no_recency_question_is_built_from_a_note_with_no_date(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="trueline-recency-"))
        notes = self.corpus(root)
        state = root / "state"
        self.assertEqual(init(notes, state).returncode, 0)
        dates = {d["id"]: d["date"] for d in documents(state)}
        recency = [q for q in questions(state) if q["family"] == "recency"]
        for q in recency:
            for source in q["sources"]:
                self.assertIsNotNone(dates[source],
                                     f"{q['question']} is answered from an undated note")
        self.assertFalse([q for q in recency if "timeout" in q["question"]],
                         "a subject stated in an undated note has no knowable current value")

    def test_a_recency_question_is_still_built_from_dated_notes(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="trueline-recency-ok-"))
        notes = root / "notes"
        notes.mkdir(parents=True)
        (notes / "jan.md").write_text(
            "---\ndate: 2024-01-05\n---\nThe timeout is 30 seconds on the ingest path.\n")
        (notes / "feb.md").write_text(
            "---\ndate: 2024-02-05\n---\nThe timeout is 45 seconds on the ingest path.\n")
        state = root / "state"
        self.assertEqual(init(notes, state).returncode, 0)
        recency = {q["question"]: q for q in questions(state) if q["family"] == "recency"}
        self.assertIn("What is the current timeout?", recency)
        self.assertEqual(recency["What is the current timeout?"]["answer"], "45 seconds")
        self.assertEqual(recency["What is the current timeout?"]["as_of"], "2024-02-05")

    def test_the_gate_says_how_many_notes_have_no_date(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="trueline-undated-note-"))
        notes = self.corpus(root)
        state = root / "state"
        self.assertEqual(init(notes, state).returncode, 0)
        r = subprocess.run([*TRUELINE, "--state", str(state), "gate", "--folder", str(notes),
                            "--fast"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("1 document(s) carry no date of their own", r.stdout)
        self.assertIn("no recency question is built from them", r.stdout)


if __name__ == "__main__":
    unittest.main()

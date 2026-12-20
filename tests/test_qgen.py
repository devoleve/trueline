"""A harder question: the record, not the words, says which value came first.

The lexical family asks with the note's own distinctive words, so the note is the top match by
plain word overlap and a bag of words answers it. The supersede family asks for the value the
newest note contradicts, and it names the newest value in the question, so word overlap points
at the wrong note and only the dates resolve it. These tests pin that shape.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from trueline_gate import qgen  # noqa: E402


def doc(i: int, date: str, text: str) -> dict:
    return {"id": f"d{i}", "path": f"n{i}.md", "source": "note", "date": date,
            "date_confidence": "frontmatter", "title": f"note {i}", "text": text,
            "chars": len(text), "links": [], "tags": [], "frontmatter_keys": ["date"]}


class SupersedeTest(unittest.TestCase):
    def corpus(self) -> list[dict]:
        return [doc(1, "2024-01-05", "The retry budget is 100 ms on the ingest path."),
                doc(2, "2024-02-05", "The retry budget is 250 ms on the ingest path."),
                doc(3, "2024-03-05", "The retry budget is 500 ms on the ingest path.")]

    def test_the_question_names_the_newest_value_and_answers_with_the_one_before(self) -> None:
        qs = [q for q in qgen.generate(self.corpus(), limit=40) if q["family"] == "supersede"]
        self.assertTrue(qs, "a subject with three values over time must produce a supersede question")
        q = qs[0]
        self.assertIn("500 ms", q["question"], "the question has to name the newest value")
        self.assertEqual(q["answer"], "250 ms", "the answer is the value before the newest")
        self.assertEqual(q["sources"], ["d2"], "the gold note is the one that held that value")

    def test_a_value_stated_in_an_undated_note_produces_no_supersede_question(self) -> None:
        corpus = self.corpus() + [doc(4, None, "The retry budget is 900 ms on the ingest path.")]
        for d in corpus:
            if d["id"] == "d4":
                d["date_confidence"] = "unknown"
        qs = [q for q in qgen.generate(corpus, limit=40) if q["family"] == "supersede"]
        self.assertFalse([q for q in qs if "retry" in q["question"]],
                         "an undated note cannot say which value came first")

    def test_the_lexical_family_gives_up_share_to_the_harder_one(self) -> None:
        caps = qgen.caps(1000)
        self.assertGreaterEqual(caps["supersede"], 100)
        self.assertLessEqual(caps["lexical"], caps["supersede"] * 2,
                             "lexical is the family word overlap already answers")


if __name__ == "__main__":
    unittest.main()

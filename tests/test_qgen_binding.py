"""A value belongs to the label in front of it, in its own clause.

"The retry budget is 400 and the queue depth is 20" states two subjects with two values. Joining
every term in the sentence to every value in it makes "budget" answerable with 20, which is the
kind of question that looks precise and is wrong. These tests pin the clause-level binding and
the subject filter that keeps units out of the subject position.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from trueline_gate import qgen  # noqa: E402


def doc(i: int, date: str, text: str) -> dict:
    return {"id": f"d{i}", "path": f"n{i}.md", "source": "note", "date": date,
            "date_confidence": "frontmatter" if date else "unknown", "title": f"note {i}",
            "text": text, "chars": len(text), "links": [], "tags": [],
            "frontmatter_keys": ["date"] if date else []}


class ClauseBindingTest(unittest.TestCase):
    def corpus(self) -> list[dict]:
        return [
            doc(1, "2024-01-05", "The retry budget is 400 rupees and the queue depth is 20 items."),
            doc(2, "2024-02-05", "The retry budget is 250 ms and the queue depth is 40 items."),
        ]

    def test_a_value_answers_the_subject_it_sits_beside(self) -> None:
        qs = qgen.generate(self.corpus(), limit=40)
        budget = next((q for q in qs if q["family"] == "recency" and "budget" in q["question"]), None)
        self.assertIsNotNone(budget, "the retry budget is a subject with two values over time")
        self.assertEqual(budget["answer"], "250 ms",
                         "the newest budget is 250 ms, not the queue depth's 40")
        # the other subject's values must not appear as this subject's answer
        budget_answers = {q["answer"] for q in qs
                          if q["family"] in {"recency", "supersede"} and "budget" in q["question"]}
        self.assertFalse(budget_answers & {"20", "40"},
                         f"a queue value leaked into a budget answer: {budget_answers}")

    def test_supersede_answers_with_the_earlier_value_of_the_same_subject(self) -> None:
        qs = [q for q in qgen.generate(self.corpus(), limit=40) if q["family"] == "supersede"]
        budget = next((q for q in qs if "budget" in q["question"]), None)
        self.assertIsNotNone(budget)
        self.assertIn("250 ms", budget["question"])
        self.assertEqual(budget["answer"], "400",
                         "the budget before 250 ms was 400, not the queue depth's 20")

    def test_a_unit_is_not_a_subject(self) -> None:
        corpus = [doc(1, "2024-01-05", "The timeout is 30 seconds on the ingest path."),
                  doc(2, "2024-02-05", "The timeout is 45 seconds on the ingest path.")]
        qs = qgen.generate(corpus, limit=40)
        units = r"(?:ms|msec|s|sec|secs|second|seconds|min|mins|minute|minutes|hour|hours|gb|mb|kb)"
        for q in qs:
            if q["family"] == "recency":
                self.assertIsNone(re.search(rf"current {units}\b", q["question"]),
                                  f"a unit is not a subject: {q['question']}")
            if q["family"] == "supersede":
                self.assertIsNone(re.search(rf"was the {units}\b", q["question"]),
                                  f"a unit is not a subject: {q['question']}")


if __name__ == "__main__":
    unittest.main()

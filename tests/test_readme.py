"""The README is the front door, so one subject gets one section.

A repeated block is not a formatting complaint. It doubles the commands the acceptance suite
runs, and the two copies drift: a change lands in one of them and the page contradicts itself
while both copies still look right. This test is the check that keeps one heading per subject.
"""
from __future__ import annotations

import re
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"


class ReadmeStructureTest(unittest.TestCase):
    def test_no_section_appears_twice(self) -> None:
        headings = [line.strip() for line in README.read_text().splitlines()
                    if re.match(r"^##\s+\S", line)]
        counts = Counter(h.lower() for h in headings)
        repeated = {h: n for h, n in counts.items() if n > 1}
        self.assertFalse(repeated, f"the README repeats {sorted(repeated)}")

    def test_the_sections_are_in_reading_order(self) -> None:
        headings = [line.strip() for line in README.read_text().splitlines()
                    if re.match(r"^##\s+\S", line)]
        self.assertGreater(len(headings), 10)
        # the problem comes first: a stranger has to know why this exists before commands
        self.assertEqual(headings[0], "## Why a percentage threshold is not enough")
        self.assertEqual(headings[-1], "## What this is not")


if __name__ == "__main__":
    unittest.main()

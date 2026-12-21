"""The front page's numbers are the numbers the commands print.

Every figure on the front page is typed into prose by hand, and prose does not fail when
the code moves. v1.1.0 shipped a page that claimed 56 demo questions where the wheel
people installed produced 25, and a 4.0% recall drop where the command printed 2.0%. The
acceptance suite catches a command that no longer runs; this catches a command that runs
and prints something else.

So this runs the commands a stranger runs first and asserts what they print against what
the page says. No expected number is stored here: the README is the expectation and the
command output is the fact, which means the test can fail in either direction, a page that
drifts from the code and a code change that makes the page wrong.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
DEMO = ROOT / "demo"
TRUELINE = [sys.executable, str(ROOT / "trueline")]

# the commands are the point, so a slow or offline machine fails loudly rather than silently
TIMEOUT = 300


def run(argv: list[str], cwd: Path) -> str:
    """Run one command the page shows, and return what it printed."""
    r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT)
    if r.returncode != 0:
        raise AssertionError(
            f"`{' '.join(argv)}` exited {r.returncode}, so the page's commands do not run:\n"
            f"{r.stdout[-2000:]}\n{r.stderr[-2000:]}"
        )
    return r.stdout


def printed(pattern: str, output: str, command: str) -> str:
    """The one number a command prints for this pattern, or a message naming the command."""
    m = re.search(pattern, output)
    if not m:
        raise AssertionError(f"`{command}` no longer prints anything matching {pattern!r}:\n{output[-2000:]}")
    return m.group(1)


def anchor(pattern: str) -> tuple[re.Match[str], int, str]:
    """Find the README sentence that states a figure, with its line number."""
    for number, line in enumerate(README.read_text().splitlines(), start=1):
        m = re.search(pattern, line)
        if m:
            return m, number, line.strip()
    raise AssertionError(
        f"README.md no longer states the figure this test reads with {pattern!r}. "
        "The page is the expectation, so the sentence has to stay on the page."
    )


class ReadmeNumbersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="trueline-readme-numbers-"))
        # the generator writes beside itself, so a copy in the temp dir keeps the checkout clean
        shutil.copy(DEMO / "make_demo.py", cls.tmp / "make_demo.py")
        run([sys.executable, str(cls.tmp / "make_demo.py")], cwd=cls.tmp)
        state = str(cls.tmp / "state")
        corpus = str(cls.tmp / "corpus-v1")
        cls.init_out = run([*TRUELINE, "--state", state, "init", "--folder", corpus, "--force"], cwd=ROOT)
        cls.gate_out = run([*TRUELINE, "--state", state, "gate", "--folder", corpus], cwd=ROOT)
        cls.gap_out = run([sys.executable, "-m", "tools.show_gap"], cwd=ROOT)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_demo_question_count_is_what_init_prints(self) -> None:
        m, line, sentence = anchor(r"the 61-note demo (\d+) \((\d+) dev, (\d+) sealed\)")
        said = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        printed_here = (
            int(printed(r"(\d+) questions \(", self.init_out, "trueline init")),
            int(printed(r"\((\d+) dev,", self.init_out, "trueline init")),
            int(printed(r"(\d+) sealed", self.init_out, "trueline init")),
        )
        self.assertEqual(
            said, printed_here,
            f"README.md:{line} says {said[0]} questions ({said[1]} dev, {said[2]} sealed) in the sentence "
            f"{sentence!r}, but `trueline init` on the demo corpus printed {printed_here[0]} questions "
            f"({printed_here[1]} dev, {printed_here[2]} sealed)",
        )

    def test_the_corpus_v1_recall_is_what_the_gate_prints(self) -> None:
        m, line, sentence = anchor(r"\| `demo/corpus-v1`, the baseline \| (\d+) \| ([\d.]+) \| exit 0 \|")
        said = (int(m.group(1)), m.group(2))
        printed_here = (
            int(printed(r"(\d+) docs\b", self.gate_out, "trueline gate")),
            printed(r"recall@5 ([\d.]+) ->", self.gate_out, "trueline gate"),
        )
        self.assertEqual(
            said, printed_here,
            f"README.md:{line} says {said[0]} documents at recall@5 {said[1]} in the row {sentence!r}, "
            f"but `trueline gate` on demo/corpus-v1 printed {printed_here[0]} documents at "
            f"recall@5 {printed_here[1]}",
        )

    def test_the_show_gap_drop_is_what_the_command_prints(self) -> None:
        m, line, sentence = anchor(r"aggregate guard \(5% tolerance\): drop ([+-][\d.]+)")
        said = m.group(1)
        printed_here = printed(r"aggregate guard \(5% tolerance\): drop ([+-][\d.]+)", self.gap_out, "python -m tools.show_gap")
        self.assertEqual(
            said, printed_here,
            f"README.md:{line} quotes the verdict {sentence!r}, but `python -m tools.show_gap` printed "
            f"drop {printed_here}",
        )

    def test_the_opening_recall_drop_is_the_one_the_command_prints(self) -> None:
        m, line, sentence = anchor(r"Recall falls (\d+\.\d+)%")
        said = m.group(1)
        drop = printed(r"aggregate guard \(5% tolerance\): drop ([+-][\d.]+)", self.gap_out, "python -m tools.show_gap")
        printed_here = f"{abs(float(drop)) * 100:.1f}"
        self.assertEqual(
            said, printed_here,
            f"README.md:{line} opens with {sentence!r}, but `python -m tools.show_gap` printed drop {drop}, "
            f"which is {printed_here}%",
        )

    def test_the_show_gap_p_value_is_what_the_command_prints(self) -> None:
        m, line, sentence = anchor(r"paired test \(alpha 0\.05\):\s+p=([\d.]+)")
        said = m.group(1)
        printed_here = printed(r"paired test \(alpha 0\.05\):\s+p=([\d.]+)", self.gap_out, "python -m tools.show_gap")
        self.assertEqual(
            said, printed_here,
            f"README.md:{line} quotes the verdict {sentence!r}, but `python -m tools.show_gap` printed "
            f"p={printed_here}",
        )

    def test_the_hard_corpus_numbers_are_what_the_ablation_prints(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="trueline-readme-hard-"))
        try:
            subprocess.run([sys.executable, "-m", "tools.make_hard", "--out", str(tmp)],
                           cwd=ROOT, check=True, capture_output=True, timeout=TIMEOUT)
            out = subprocess.run([sys.executable, "-m", "tools.chunk_ablation", "--folder", str(tmp)],
                                 cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT).stdout
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        rows = [("five notes at random", r"chance\s+recall@5 ([\d.]+)"),
                ("BM25 over whole notes, which is the gate's arm C", r"document\s+recall@5 ([\d.]+)"),
                ("BM25 over 100-word windows of each note", r"chunked\s+recall@5 ([\d.]+)")]
        for row, pattern in rows:
            m, line, sentence = anchor(r"\| " + re.escape(row) + r" \| ([\d.]+) \|")
            said = m.group(1)
            printed_here = printed(pattern, out, "python -m tools.chunk_ablation")
            self.assertEqual(
                said, printed_here,
                f"README.md:{line} says {said} for {sentence!r}, but the ablation printed {printed_here}",
            )

    def test_the_install_line_is_the_package_by_name(self) -> None:
        text = README.read_text()
        installs = [line.strip() for line in text.splitlines()
                    if line.strip().startswith("pip install trueline-gate")]
        self.assertTrue(installs, "README.md no longer shows `pip install trueline-gate`")
        self.assertNotIn(
            "releases/download", text,
            "README.md points at a release asset again. The version is stated in pyproject.toml "
            "and the package is installed by name, so a second URL is a second copy of the "
            "version, which is how 0.3.0 came to name two different wheels",
        )


if __name__ == "__main__":
    unittest.main()

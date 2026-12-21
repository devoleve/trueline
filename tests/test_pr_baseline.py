"""The bug this file exists for.

On a pull request the checkout contains the corpus change. If the branch also carries a
regenerated baseline, `gate` compares the new corpus against itself and passes, which is
the tool failing in its primary use case. The gate has to read the baseline from the
branch the change is going into.

The test builds a real git repository with a main branch and a branch that moved the
corpus and the baseline together, then asserts the old behaviour passes and the new one
fails.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# The generator is deterministic (ties break on (df, term)); the pin is a belt-and-braces guard.
os.environ.setdefault("PYTHONHASHSEED", "0")

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"
TRUELINE = [sys.executable, str(ROOT / "trueline")]


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
                        "PATH": os.environ.get("PATH", ""), "HOME": str(cwd)})


class PullRequestBaselineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run([sys.executable, str(DEMO / "make_demo.py")], check=True,
                       stdout=subprocess.DEVNULL, cwd=ROOT)
        cls.tmp = Path(tempfile.mkdtemp(prefix="trueline-pr-"))
        repo = cls.tmp / "repo"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        shutil.copytree(DEMO / "corpus-v1", repo / "notes")
        subprocess.run([*TRUELINE, "--state", ".trueline", "init", "--folder", "notes"],
                       cwd=repo, check=True, stdout=subprocess.DEVNULL)
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "main: corpus and baseline")
        # the pull request: the corpus moves and the author re-baselines in the same commit
        shutil.rmtree(repo / "notes")
        shutil.copytree(DEMO / "corpus-v2", repo / "notes")
        subprocess.run([*TRUELINE, "--state", ".trueline", "init", "--folder", "notes", "--force"],
                       cwd=repo, check=True, stdout=subprocess.DEVNULL)
        git(repo, "checkout", "-q", "-b", "the-pull-request")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "pr: import the folder again and re-baseline")
        cls.repo = repo

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def gate(self, *extra: str) -> int:
        return subprocess.run([*TRUELINE, "--state", ".trueline", "gate", "--folder", "notes", *extra],
                              cwd=self.repo, stdout=subprocess.DEVNULL).returncode

    def test_against_itself_the_gate_passes_and_that_is_the_bug(self) -> None:
        self.assertEqual(self.gate(), 0,
                         "with the branch's own baseline the gate cannot see the change; "
                         "this passing is the bug, not the behaviour")

    def test_against_the_base_branch_the_gate_fails(self) -> None:
        self.assertEqual(self.gate("--baseline-ref", "main"), 1,
                         "reading the baseline from main is what makes a pull-request gate real")


if __name__ == "__main__":
    unittest.main()

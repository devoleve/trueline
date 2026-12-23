"""Run the composite action's script against a baseline with excluded files."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires a POSIX Bash launcher")
class ActionExcludeTest(unittest.TestCase):
    def test_action_and_baseline_must_agree_on_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            notes = repo / "notes"
            shutil.copytree(ROOT / "fixtures" / "quotes", notes)
            (notes / "old notes").mkdir()
            (notes / "old notes" / "draft.md").write_text("Draft")
            (notes / "-private.md").write_text("Private")
            subprocess.run(
                [sys.executable, str(ROOT / "trueline"), "init", "--folder", "notes",
                 "--exclude", "old notes/*.md", "--exclude=-private.md"],
                cwd=repo, check=True, capture_output=True,
            )
            for patterns, code, verdict in [
                ("old notes/*.md\r\n\r\n-private.md", 0, "pass"),
                ("old notes/*.md\n", 2, "error"),
            ]:
                with self.subTest(patterns=patterns):
                    output = repo / "output"
                    output.write_text("")
                    env = {
                        "PATH": os.pathsep.join([str(ROOT), os.environ["PATH"]]),
                        "INPUT_INSTALL": "false", "INPUT_BASELINE_REF": "none",
                        "INPUT_FAIL_ON_REGRESSION": "false", "INPUT_FOLDER": "notes",
                        "INPUT_EXCLUDE": patterns, "GITHUB_OUTPUT": str(output),
                    }
                    run = subprocess.run(
                        ["bash", str(ROOT / "scripts" / "action-gate.sh")],
                        cwd=repo, env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(run.returncode, code, run.stdout + run.stderr)
                    if code == 2:
                        self.assertIn("baseline --exclude patterns", run.stderr)
                    self.assertIn(f"verdict={verdict}", output.read_text().splitlines())
                    self.assertIn(f"exit-code={code}", output.read_text().splitlines())

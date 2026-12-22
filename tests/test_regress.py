"""The gate has one job: pass on the corpus it was built from, fail on the one that moved."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import sys
import unittest
from pathlib import Path

# The question generator is deterministic: equal-frequency ties break on (df, term), not
# on set order, so the same corpus yields the same question set in any process. This pin
# stays as a belt-and-braces guard for anything else that might read a hash order.
os.environ.setdefault("PYTHONHASHSEED", "0")

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"


class TinyCorpusTest(unittest.TestCase):
    def test_no_ranked_questions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "notes"
            folder.mkdir()
            (folder / "a.md").write_text("the retention is 121 days\n", encoding="utf-8")
            for verb in ("init", "run"):
                result = subprocess.run(
                    [sys.executable, str(ROOT / "trueline"), "--state", str(Path(tmp) / "state"),
                     verb, "--folder", str(folder)], check=True, capture_output=True, text=True)
                self.assertIn("no scored retrieval questions", result.stdout)
                self.assertIn("another note", result.stdout)
                self.assertNotIn("0/0 pass", result.stdout)
                self.assertNotIn("nothing to fix", result.stdout)
                self.assertNotIn("use bm25", result.stdout)


class GateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run([sys.executable, str(DEMO / "make_demo.py")], check=True,
                       stdout=subprocess.DEVNULL, cwd=ROOT)
        cls.state = ROOT / "tests" / ".trueline-test"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(cls.state), "init",
                        "--folder", str(DEMO / "corpus-v1"), "--force"], check=True,
                       stdout=subprocess.DEVNULL, cwd=ROOT)

    def gate(self, folder: str) -> int:
        return subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(self.state), "gate",
                               "--folder", str(DEMO / folder)], cwd=ROOT,
                              stdout=subprocess.DEVNULL).returncode

    def test_passes_on_the_baseline_corpus(self) -> None:
        self.assertEqual(self.gate("corpus-v1"), 0)

    def test_fails_on_the_corpus_that_moved(self) -> None:
        self.assertEqual(self.gate("corpus-v2"), 1)


    def gate_json(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ROOT / "trueline"), "--state", str(self.state), "gate",
             "--folder", str(DEMO / "corpus-v1"), "--fast", "--json", *args],
            cwd=ROOT, capture_output=True, text=True)

    def test_rejects_invalid_gate_thresholds_before_a_verdict(self) -> None:
        invalid = [
            ("--tolerance", "-1"),
            ("--latency-factor", "-1"),
        ] + [(flag, value)
             for flag in ("--tolerance", "--alpha", "--latency-factor")
             for value in ("nan", "inf", "-inf")]
        for flag, value in invalid:
            with self.subTest(flag=flag, value=value):
                result = self.gate_json(f"{flag}={value}")
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn(flag, result.stderr)

    def test_zero_thresholds_keep_unchanged_corpus_passing(self) -> None:
        def reject_nonfinite(value: str) -> None:
            raise ValueError(f"non-finite JSON constant: {value}")

        for flag in ("--tolerance", "--latency-factor"):
            with self.subTest(flag=flag):
                result = self.gate_json(flag, "0")
                self.assertEqual(result.returncode, 0, result.stderr)
                verdict = json.loads(result.stdout, parse_constant=reject_nonfinite)
                self.assertFalse(verdict["failed"])


class SecondShapeTest(unittest.TestCase):
    """The gate has to work on a corpus it was not designed around, not just the demo."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.state = ROOT / "tests" / ".trueline-quotes"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(cls.state), "init",
                        "--folder", str(ROOT / "fixtures" / "quotes"), "--force"], check=True,
                       stdout=subprocess.DEVNULL, cwd=ROOT)

    def gate(self, folder: str) -> int:
        return subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(self.state), "gate",
                               "--folder", str(ROOT / "fixtures" / folder)], cwd=ROOT,
                              stdout=subprocess.DEVNULL).returncode

    def test_passes_on_the_corpus_it_was_built_from(self) -> None:
        self.assertEqual(self.gate("quotes"), 0)

    def test_stays_quiet_on_an_import_that_only_adds_noise(self) -> None:
        # This used to exit 1, and both causes it named were a defect in the tokenizer rather
        # than in the import: a full stop was part of a token, so a note whose answer word ended
        # a sentence was indexed as "forget." and never matched the question asking for
        # "forget", while a tag note that repeated the word mid-list did match. The gold note
        # lost to the tag note for a reason the import had nothing to do with. Fixed, the import
        # is quiet, which is what a regression detector owes a change that regresses nothing.
        # The import adds 49 documents; fixtures/expected.json records the verdict.
        self.assertEqual(self.gate("quotes-imported"), 0)


class CommittedBaselineTest(unittest.TestCase):
    """The baseline this repo commits must be a fact about the corpus, not about a machine."""

    def test_it_records_no_backend_and_no_absolute_path(self) -> None:
        baseline = json.loads((ROOT / "fixtures" / "baseline" / "baseline.json").read_text(encoding="utf-8"))
        self.assertIsNone(baseline.get("embedder"),
                          "a committed baseline must not record a machine-specific backend")
        self.assertEqual(baseline.get("retriever"), "bm25")
        self.assertFalse(str(baseline.get("folder", "")).startswith("/"),
                         "the recorded folder must be relative")
        self.assertEqual(baseline.get("k"), 5)
        self.assertEqual(baseline.get("bm25"), {"k1": 1.5, "b": 0.75})

    def test_gating_it_on_an_untouched_corpus_passes_without_a_dense_extra(self) -> None:
        r = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", "fixtures/baseline", "gate",
                            "--folder", "fixtures/quotes", "--fast"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("embedding model changed", r.stdout + r.stderr)


class FixtureCountsTest(unittest.TestCase):
    """The README quotes these four rows. A generator change must fail here, not there."""

    EXPECTED = {
            "code": {
                    "documents": 6,
                    "questions": 11,
                    "dev": 10,
                    "sealed": 1
            },
            "transcripts": {
                    "documents": 3,
                    "questions": 9,
                    "dev": 9,
                    "sealed": 0
            },
            "pdf": {
                    "documents": 2,
                    "questions": 7,
                    "dev": 7,
                    "sealed": 0
            },
            "quotes": {
                    "documents": 24,
                    "questions": 21,
                    "dev": 17,
                    "sealed": 4
            }
    }

    def test_each_fixture_derives_the_recorded_number_of_questions(self) -> None:
        try:
            import pypdf  # noqa: F401
            has_pdf = True
        except ImportError:
            has_pdf = False
        for name, want in self.EXPECTED.items():
            if name == "pdf" and not has_pdf:
                continue          # the docs extra is optional; the count is checked when it is there
            with self.subTest(fixture=name):
                state = ROOT / "tests" / f".trueline-count-{name}"
                subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "init",
                                "--folder", str(ROOT / "fixtures" / name), "--force"],
                               check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
                questions = [json.loads(l) for l in
                             (state / "questions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
                baseline = json.loads((state / "baseline.json").read_text(encoding="utf-8"))
                self.assertEqual(baseline["docs"], want["documents"], name)
                self.assertEqual(len(questions), want["questions"], name)
                self.assertEqual(len(baseline["dev"]), want["dev"], name)
                self.assertEqual(len(baseline["sealed"]), want["sealed"], name)


class ExpectedFixtureTest(unittest.TestCase):
    """fixtures/expected.json is a claim, and this is the check that keeps it one."""

    def test_the_recorded_numbers_are_the_numbers_the_tool_produces(self) -> None:
        expected = json.loads((ROOT / "fixtures" / "expected.json").read_text(encoding="utf-8"))["expected"]
        state = ROOT / "tests" / ".trueline-expected"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "init",
                        "--folder", str(ROOT / "fixtures" / "quotes"), "--force"],
                       check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
        questions = [json.loads(l) for l in
                     (state / "questions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        self.assertEqual(len(questions), expected["init"]["questions"])

        same = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "gate",
                               "--folder", str(ROOT / "fixtures" / "quotes"), "--fast"],
                              cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(same.returncode, expected["gate_same_corpus"]["exit"], same.stdout)

        moved = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "gate",
                                "--folder", str(ROOT / "fixtures" / "quotes-imported"),
                                "--fast", "--json"],
                               cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(moved.returncode, expected["gate_moved_corpus"]["exit"], moved.stdout)
        body = json.loads(moved.stdout)
        self.assertAlmostEqual(body["deltas"]["C"]["after"],
                               expected["gate_moved_corpus"]["recall_after"], places=2)
        self.assertEqual(sorted(body["causes"]), sorted(expected["gate_moved_corpus"]["causes"]))


class ReportAgreesWithTerminalTest(unittest.TestCase):
    """The report is built from the same result the terminal prints, so they cannot differ."""

    def test_the_verdict_and_the_tolerance_are_the_same_in_both(self) -> None:
        state = ROOT / "tests" / ".trueline-agree"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "init",
                        "--folder", str(DEMO / "corpus-v1"), "--force"],
                       check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
        # both guards have to be loosened: the demo's moved corpus breaks six questions one way
        # (p=0.016), so a loose tolerance alone no longer passes it, and that is the paired test
        # doing its job rather than a change in the report
        for extra, expected in (([], 1), (["--tolerance", "1.0", "--alpha", "0.001"], 0)):
            with self.subTest(args=extra):
                html = Path(tempfile.mkdtemp(prefix="trueline-report-")) / "agree.html"
                terminal = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "gate",
                                           "--folder", str(DEMO / "corpus-v2"), "--fast",
                                           "--report", str(html), *extra],
                                          cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(terminal.returncode, expected, terminal.stdout)
                page = html.read_text(encoding="utf-8")
                said_failed = ">Failed<" in page
                self.assertEqual(said_failed, expected == 1,
                                 "the page and the exit code disagree")
                if expected == 0:
                    self.assertIn(">Passed<", page)


class ReportTest(unittest.TestCase):
    """The report is built from the same gate result the terminal prints."""

    def test_a_failing_gate_writes_both_formats_with_the_cause_in_them(self) -> None:
        state = ROOT / "tests" / ".trueline-report"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "init",
                        "--folder", str(DEMO / "corpus-v1"), "--force"],
                       check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
        html_path = ROOT / "tests" / ".report.html"
        md_path = ROOT / "tests" / ".report.md"
        r = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "gate",
                            "--folder", str(DEMO / "corpus-v2"), "--fast",
                            "--report", str(html_path)],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        html = html_path.read_text(encoding="utf-8")
        self.assertIn("Failed", html)
        self.assertIn("near-duplicate dilution", html)
        self.assertIn("dedupe on ingest", html)
        self.assertIn("Paired test", html)

        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "gate",
                        "--folder", str(DEMO / "corpus-v2"), "--fast",
                        "--report", str(md_path)],
                       cwd=ROOT, capture_output=True, text=True)
        md = md_path.read_text(encoding="utf-8")
        self.assertIn("trueline gate: failed", md)
        self.assertIn("- cause:", md)
        self.assertIn("- fix:", md)


class McpServerTest(unittest.TestCase):
    """The MCP tools are the CLI, reached over the protocol an agent speaks."""

    def test_the_server_lists_the_four_verbs(self) -> None:
        try:
            import mcp  # noqa: F401
        except ImportError:
            self.skipTest("mcp is an optional extra")
        import asyncio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def names() -> set[str]:
            params = StdioServerParameters(command=str(Path(sys.executable)),
                                           args=["-m", "trueline_gate.mcp_server"])
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    return {t.name for t in (await session.list_tools()).tools}

        self.assertEqual(asyncio.run(names()),
                         {"trueline_init", "trueline_gate", "trueline_explain", "trueline_run"})

    def test_the_tool_output_is_the_cli_output(self) -> None:
        try:
            import mcp  # noqa: F401
        except ImportError:
            self.skipTest("mcp is an optional extra")
        from trueline_gate.mcp_server import trueline_gate as tool_gate

        state = ROOT / "tests" / ".trueline-mcp"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "init",
                        "--folder", str(DEMO / "corpus-v1"), "--force"],
                       check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
        # the tool runs the CLI with these arguments; the CLI with the same arguments must
        # produce the same text, which is the claim "one code path" makes
        # full=False is the CLI's --fast, and the default is auto on both sides
        out = tool_gate(folder=str(DEMO / "corpus-v2"), state=str(state), full=False)
        cli = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "gate",
                              "--folder", str(DEMO / "corpus-v2"), "--fast"],
                             cwd=ROOT, capture_output=True, text=True)
        def stable(text: str) -> list[str]:
            # the latency line is the one number that moves between two runs by design
            return [ln for ln in text.strip().splitlines() if "latency  median" not in ln]

        body = out.split("\n\n", 1)[1]
        self.assertEqual(stable(body), stable(cli.stdout))


class AnswersVerbTest(unittest.TestCase):
    """Answer-level metrics are opt-in and never on the gate's path."""

    def test_it_runs_without_a_model_and_says_so(self) -> None:
        state = ROOT / "tests" / ".trueline-answers"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "init",
                        "--folder", str(DEMO / "corpus-v1"), "--force"],
                       check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
        r = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "answers",
                            "--folder", str(DEMO / "corpus-v1"), "--limit", "6"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("cited the note the answer came from", r.stdout)
        self.assertIn("not part of gate", r.stdout)

    def test_judging_without_a_model_refuses_with_the_variable_name(self) -> None:
        state = ROOT / "tests" / ".trueline-answers"
        env = {k: v for k, v in os.environ.items() if k != "TRUELINE_LLM_URL"}
        r = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "answers",
                            "--folder", str(DEMO / "corpus-v1"), "--limit", "2", "--judge"],
                           cwd=ROOT, capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 2, "a configuration error is not a verdict")
        self.assertIn("TRUELINE_LLM_URL", r.stdout + r.stderr)


class ExternalRetrieverTest(unittest.TestCase):
    """A team's own retriever can be gated without replacing its index."""

    def test_a_perfect_retriever_passes_and_an_empty_one_fails(self) -> None:
        state = ROOT / "tests" / ".trueline-retriever"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "init",
                        "--folder", str(DEMO / "corpus-v1"), "--force"],
                       check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
        # the passing half: the same retriever on both sides of the comparison must pass,
        # because nothing about the instrument changed
        passing_state = ROOT / "tests" / ".trueline-retriever-pass"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(passing_state), "init",
                        "--folder", str(DEMO / "corpus-v1"), "--force",
                        "--retriever", "tests.fake_retriever:make_order"],
                       check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
        passing = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(passing_state), "gate",
                                  "--folder", str(DEMO / "corpus-v1"), "--fast",
                                  "--retriever", "tests.fake_retriever:make_order"],
                                 cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(passing.returncode, 0, passing.stdout + passing.stderr)
        self.assertIn("recall@5", passing.stdout)
        # the same corpus through a retriever that returns nothing: the gate must notice
        r = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "gate",
                            "--folder", str(DEMO / "corpus-v1"), "--fast",
                            "--retriever", "tests.fake_retriever:make_empty"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("different instrument", r.stdout + r.stderr)

    def test_swapping_the_retriever_is_reported_as_a_change_of_instrument(self) -> None:
        state = ROOT / "tests" / ".trueline-retriever2"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "init",
                        "--folder", str(DEMO / "corpus-v1"), "--force"],
                       check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
        r = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "gate",
                            "--folder", str(DEMO / "corpus-v1"), "--fast",
                            "--retriever", "tests.fake_retriever:make_empty"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertIn("different instrument", r.stdout + r.stderr)


class CoverageTest(unittest.TestCase):
    """A few hundred notes must get a question set that can see one note change."""

    def test_a_few_hundred_notes_get_a_survey_not_a_sample(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="trueline-coverage-"))
        notes = root / "notes"
        notes.mkdir()
        # every note carries its own rare token, which is what a real vault has and what a
        # survey needs: a corpus of fourteen repeated words cannot support one question per note
        for i in range(200):
            unique = f"zq{i:03d}term"
            (notes / f"note-{i:03d}.md").write_text(
                f"---\ndate: 2024-{(i % 12) + 1:02d}-{(i % 27) + 1:02d}\n---\n"
                f"The {unique} review covered the ledger and the invoice for item {i}. "
                f"Handover notes followed.\n")
        state = root / ".trueline"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "init",
                        "--folder", str(notes)], check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
        questions = [json.loads(line) for line in
                     (state / "questions.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        sources = {s for q in questions for s in q.get("sources", [])}
        coverage = len(sources) / 200
        self.assertGreaterEqual(coverage, 0.40,
                                f"{len(questions)} questions cover {coverage:.0%} of 200 notes")
        # the count is a floor, not the goal: this corpus repeats its vocabulary, so 85
        # questions over 85 notes is a survey of it, and the real vault measured 187 over 105
        self.assertGreaterEqual(len(questions), 80,
                                f"{len(questions)} questions is a sample, not a survey")


class NoteRemovedTest(unittest.TestCase):
    """A question whose source document left the corpus is a corpus fact, not a coin flip."""

    def _corpus(self, root: Path) -> None:
        (root / "notes").mkdir(parents=True)
        (root / "notes" / "retention.md").write_text(
            "---\ndate: 2024-02-27\n---\nLog retention is thirty days and legal wants ninety.\n")
        (root / "notes" / "deploys.md").write_text(
            "---\ndate: 2024-03-04\n---\nDeploys leave from main once the gate is green.\n")
        (root / "notes" / "oncall.md").write_text(
            "---\ndate: 2024-03-11\n---\nOn-call handover is Monday at ten in the runbook channel.\n")

    def test_deleting_the_source_note_fails_on_the_protocol_cause(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="trueline-removed-"))
        self._corpus(root)
        state = root / ".trueline"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "init",
                        "--folder", str(root / "notes")], check=True,
                       stdout=subprocess.DEVNULL, cwd=ROOT)
        questions = [json.loads(line) for line in
                     (state / "questions.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        target = next(q for q in questions if q["family"] == "lexical")
        source = target["sources"][0]
        baseline = json.loads((state / "baseline.json").read_text(encoding="utf-8"))
        path_by_id = {d["id"]: d["path"] for d in
                      (json.loads(line) for line in
                       (state / "corpus" / "documents.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())}
        (root / "notes" / path_by_id[source]).unlink()

        r = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "gate",
                            "--folder", str(root / "notes")], capture_output=True, text=True,
                           cwd=ROOT)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("no longer in the corpus", r.stdout)
        self.assertIn(target["id"], r.stdout)
        self.assertTrue(baseline["per_question"][target["id"]]["pass"])

    def test_renaming_the_source_note_does_not_fail(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="trueline-renamed-"))
        self._corpus(root)
        state = root / ".trueline"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "init",
                        "--folder", str(root / "notes")], check=True,
                       stdout=subprocess.DEVNULL, cwd=ROOT)
        questions = [json.loads(line) for line in
                     (state / "questions.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        target = next(q for q in questions if q["family"] == "lexical")
        source = target["sources"][0]
        path_by_id = {d["id"]: d["path"] for d in
                      (json.loads(line) for line in
                       (state / "corpus" / "documents.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())}
        old = root / "notes" / path_by_id[source]
        old.rename(old.with_name("renamed-" + old.name))

        r = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "gate",
                            "--folder", str(root / "notes")], capture_output=True, text=True,
                           cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("renamed", r.stdout.lower())


class CountingAgreementTest(unittest.TestCase):
    """A counting question asked at init must still be answerable at gate."""

    def test_the_stored_answer_is_what_a_rescan_says(self) -> None:
        state = ROOT / "tests" / ".trueline-count"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(state), "init",
                        "--folder", str(DEMO / "corpus-v1"), "--force"],
                       check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
        questions = [json.loads(line) for line in
                     (state / "questions.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        counts = [q for q in questions if q["family"] == "counting"]
        self.assertTrue(counts, "the demo corpus should produce counting questions")
        from trueline_gate import counting
        from trueline_gate.retrieval import Corpus
        corpus = Corpus(state / "corpus")
        for q in counts:
            with self.subTest(question=q["question"]):
                got, _ = counting.answer(corpus, q["question"])
                self.assertEqual(got, str(q["answer"]),
                                 "the count a gate run computes must equal the stored one")


class LatencyGuardTest(unittest.TestCase):
    """Reported always, blocking only when the caller names a factor."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.state = ROOT / "tests" / ".trueline-latency"
        subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(cls.state), "init",
                        "--folder", str(DEMO / "corpus-v1"), "--force"],
                       check=True, stdout=subprocess.DEVNULL, cwd=ROOT)

    def gate(self, *extra: str) -> tuple[int, str]:
        r = subprocess.run([sys.executable, str(ROOT / "trueline"), "--state", str(self.state), "gate",
                            "--folder", str(DEMO / "corpus-v1"), "--fast", *extra],
                           cwd=ROOT, capture_output=True, text=True)
        return r.returncode, r.stdout

    def test_it_reports_without_failing_by_default(self) -> None:
        code, out = self.gate()
        self.assertIn("latency", out)
        self.assertIn("reported only", out)
        self.assertEqual(code, 0)

    def test_a_factor_makes_it_block(self) -> None:
        # 0.01 means "fail if slower than a hundredth of the baseline", which any run is
        code, out = self.gate("--latency-factor", "0.01")
        self.assertEqual(code, 1, out)
        self.assertIn("median retrieval time", out)


class BM25PathsTest(unittest.TestCase):
    """The numpy path and the pure path must not disagree about a verdict."""

    def test_the_two_scorers_return_the_same_top_k(self) -> None:
        sys.path.insert(0, str(ROOT))
        from trueline_gate import bm25

        docs = {
            "a": "The ingest timeout is 30 seconds and the queue alert fires at 500 messages.",
            "b": "The queue alert fires at 800 messages after two weeks of tuning.",
            "c": "The ingest timeout is 45 seconds now; the queue alert is unchanged.",
            "d": "Nothing here mentions either of those words at all.",
        }
        index = bm25.BM25(docs)
        queries = ["what is the ingest timeout", "queue alert messages", "tuning two weeks"]
        fast = [index.search(q, k=3) for q in queries]

        saved = bm25._np
        bm25._np = None
        try:
            slow_index = bm25.BM25(docs)
            slow = [slow_index.search(q, k=3) for q in queries]
        finally:
            bm25._np = saved

        self.assertEqual([[d for d, _ in r] for r in fast], [[d for d, _ in r] for r in slow],
                         "the accelerated scorer changed the ranking")
        for a, b in zip(fast, slow):
            for (_, sa), (_, sb) in zip(a, b):
                self.assertAlmostEqual(sa, sb, places=9)


class PairedTest(unittest.TestCase):
    """The gate's decision is a paired test on the questions that changed state."""

    def test_a_few_flips_are_not_evidence(self) -> None:
        sys.path.insert(0, str(ROOT))
        from trueline_gate.regress import paired_p
        self.assertGreater(paired_p(3, 0), 0.05, "3 flips out of a small set is not distinguishable from noise")
        self.assertGreater(paired_p(6, 1), 0.05)

    def test_enough_flips_in_one_direction_are(self) -> None:
        sys.path.insert(0, str(ROOT))
        from trueline_gate.regress import paired_p
        self.assertLess(paired_p(5, 0), 0.05)
        self.assertLess(paired_p(7, 1), 0.05)
        self.assertLess(paired_p(12, 2), 0.05)

    def test_recoveries_are_not_regressions(self) -> None:
        sys.path.insert(0, str(ROOT))
        from trueline_gate.regress import paired_p
        self.assertEqual(paired_p(0, 6), 1.0, "nothing broke, so there is nothing to test")
        self.assertGreater(paired_p(4, 4), 0.05, "a wash is a wash")


class RuleTest(unittest.TestCase):
    def test_every_rule_declares_its_basis(self) -> None:
        sys.path.insert(0, str(ROOT))
        from trueline_gate.rules import RULES
        for name, r in RULES.items():
            self.assertIn(r["basis"], {"measured", "hypothesis", "protocol"}, name)
            self.assertTrue(r["fix"] and r["evidence"] and r["source"], name)
        measured = [n for n, r in RULES.items() if r["basis"] == "measured"]
        self.assertGreaterEqual(len(measured), 3, "the measured rules are the point of the table")


class ExcludeTest(unittest.TestCase):
    def test_patterns_and_baseline_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            notes = Path(tmp) / "notes"
            (notes / "archive").mkdir(parents=True)
            (notes / "a.md").write_text("The retention is 121 days.", encoding="utf-8")
            (notes / "archive/b.md").write_text("Obsolete retention.", encoding="utf-8")

            def command(verb, *args):
                return subprocess.run(
                    [sys.executable, str(ROOT / "trueline"), "--state", str(state),
                     verb, "--folder", str(notes), *args], capture_output=True, text=True)

            flags = ["--exclude", "archive/*", "--exclude", "*/b.md", "--exclude", "typo/*"]
            result = command("init", *flags)
            self.assertEqual(result.returncode, 0, result.stderr)
            rows = (state / "corpus/documents.jsonl").read_text(encoding="utf-8")
            self.assertEqual(json.loads(rows)["path"], "a.md")
            mismatch = command("gate", "--fast")
            self.assertEqual(mismatch.returncode, 2)
            self.assertIn("--exclude", mismatch.stderr)
            for verb in ("gate", "answers"):
                result = command(verb, "--json", "--exclude", "typo/*", *flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("matched no files", result.stderr)
                self.assertEqual(json.loads(result.stdout)["unmatched_excludes"], ["typo/*"])

    def test_filter_changes_invalidate_snapshot(self):
        from trueline_gate.regress import snapshot

        with tempfile.TemporaryDirectory() as tmp:
            notes = Path(tmp) / "notes"
            notes.mkdir()
            (notes / "a.md").write_text("A note.", encoding="utf-8")
            state = Path(tmp) / "state"
            self.assertEqual(len(snapshot(notes, state)["docs"]), 1)
            self.assertEqual(snapshot(notes, state, exclude=["*.md"])["docs"], [])
            self.assertEqual(len(snapshot(notes, state)["docs"]), 1)


class SnapshotCacheTest(unittest.TestCase):
    """A second snapshot of an unchanged folder has to reuse the first parse.

    The cache is what makes a gate affordable on a large corpus, and two pull
    requests in a row have changed how its manifest is shaped, so the reuse is
    asserted directly rather than inferred from a fast run.
    """

    def test_second_snapshot_reuses_the_first_parse(self) -> None:
        from trueline_gate.regress import snapshot

        with tempfile.TemporaryDirectory() as tmp:
            notes = Path(tmp) / "notes"
            (notes / "sub").mkdir(parents=True)
            (notes / "a.md").write_text("Retention is 121 days.\n", encoding="utf-8")
            (notes / "sub" / "b.md").write_text("Backups run nightly.\n", encoding="utf-8")
            state = Path(tmp) / "state"
            first = snapshot(notes, state)
            second = snapshot(notes, state)
            self.assertFalse(first.get("reused"), "the first snapshot reported a cache hit")
            self.assertTrue(second.get("reused"), "the second snapshot re-parsed an unchanged folder")
            self.assertEqual(first["digest"], second["digest"])
            self.assertEqual(len(first["docs"]), len(second["docs"]))


if __name__ == "__main__":
    unittest.main()

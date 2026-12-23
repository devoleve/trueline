# trueline

You change a chunker, re-import a folder, or add a week of meeting notes, and search gets quietly worse. No error, no failing test, nothing in the logs. The first you hear about it is someone who could not find a note they know exists.

**Trueline answers "did my last change make retrieval worse", not "how good is my retrieval".** It records a baseline of the questions your corpus can answer, re-runs the same questions on every change, and exits 1 with the cause and the fix when one stops working. No key, no model, no network.

```bash
make demo-gate      # from a clone: the first gate passes, the second must fail
```

It needs Python 3.10 and nothing else. That command builds two small corpora, gates both, and prints the reason the second one failed.

## Why a percentage threshold is not enough

4,000 notes, 364 questions of which 291 are dev, 138 with an answer that currently comes back. Five notes get flooded with short notes repeating their words, the shape an index dump leaves behind. Six questions stop working. Recall falls 2.0%.

A 5% threshold passes that change. It is under tolerance, and the average moved by less than the number someone picked. `python -m tools.show_gap` reproduces it, and prints both verdicts:

```console
6 of 291 dev questions regressed, 1 causes:
   6  tag list    8 added notes are shorter than half the gold note and carry 2 of the question's terms, ...

aggregate guard (5% tolerance): drop +0.020 -> pass
paired test (alpha 0.05):       p=0.016 -> FAIL
```

The decision is two guards, and either one fails the build:

- **the paired test**: McNemar's exact test on the questions that changed state. If the change were noise, each flip would be a coin, so six flips one way and none the other is not noise;
- **the aggregate**: a drop in recall beyond `--tolerance` (5% by default), which catches a broad shallow slide that never reaches significance on any single question.

A question that flips is evidence, not a verdict. If neither guard fires, the gate passes and prints a warning naming what flipped, because one flip out of twenty is exactly what noise looks like. That is the whole idea: a threshold asks whether the average moved enough, a test asks whether the change is distinguishable from chance on the same questions, and the gate uses both.

The corpus generator behind that example is in the repo (`tools/make_wide.py`): synthetic, fixed seed, a stated model of what a corpus is. The numbers above are from a run.

## Commands

```console
$ trueline init --folder notes          # build the question set, store a baseline
$ trueline gate --folder notes          # compare, name the cause, exit 1 on a regression
$ trueline run --folder notes           # every arm this machine can run, one verdict
```

The fourth verb is `explain`. When a question breaks, the gate prints its id, and
`trueline explain <id> --folder notes` takes that one apart. The ids are derived from your
corpus, so the id to paste is the one the gate printed rather than one from this page.

```bash
pip install trueline-gate
```

The package name is **`trueline-gate`, not `trueline`**: there is
an unrelated, dormant `trueline` on PyPI (a spec-driven-development tool for Claude Code),
and `pip install trueline` gets you that one, along with a `trueline` command of its own.
The name is the only route this page gives. A release-asset URL is a second copy of the
version, and 0.3.0 is what that cost: one number, two wheels, two different builds, and no way
for a reader to tell which one they had. See
[the troubleshooting note](#pip-install-trueline-installed-something-else).

To leave out archives and drafts, pass `--exclude 'archive/*' --exclude '*/drafts/*'`
to `init`, `run`, `gate` and `answers`. Quote the patterns so your shell leaves them
intact. Matching is case-sensitive against the whole relative path with forward
slashes. A star can span directories. Use the same set of patterns when gating
the baseline. Unmatched patterns produce a warning and appear in
`unmatched_excludes` in JSON output.

## What the numbers are, from runs in this repo

Demo corpora, `python demo/make_demo.py`: 61 dated notes, then the same journal six weeks later after an import added 50 documents and deleted one.

| corpus | documents | recall@5 | gate | what it named |
|---|---|---|---|---|
| `demo/corpus-v1`, the baseline | 61 | 0.93 | exit 0 | nothing moved |
| `demo/corpus-v2`, after the bad import | 110 | 0.93 → 0.70 | exit 1 | 6 of 46 dev questions regressed, causes near-duplicate dilution and term flood. Six one-way flips give p=0.016, so the paired test is what fails this one |
| `fixtures/quotes` → `fixtures/quotes-imported`, a second corpus shape | 24 → 72 | 1.00 → 1.00 | exit 0 | nothing: the import adds 49 noise documents and no dev question loses its note |

`fixtures/quotes` is 24 short notes with no identifiers and no dates, 21 questions (17 dev, 4 sealed), recall@5 1.00. The imported variant adds one tag note and one summary note per source note. It used to report two regressions there, and both were a defect in the tokenizer rather than the import, which is in the CHANGELOG; it is now the one measured case of the gate staying quiet on a change that regresses nothing.

Four arms, one corpus, one question set: `trueline run --folder <corpus> --full` prints the table for
whatever corpus you point it at, and that is the only place those numbers live. There is no committed
full-arm table in this README because the corpus it would describe is not in the repo, and a number
without its corpus is not a measurement.

## What a red gate looks like

Real output, from the command `make demo-gate` runs. Nothing is edited for length: the
latency line and the `auto` line are part of it.

```console
$ trueline --state .trueline-demo gate --folder demo/corpus-v2
trueline gate  demo/corpus-v2
  baseline 2026-12-20T19:26  61 docs  digest 61b4aec97a42
  now      110 docs  digest c21d92dc7c2e  (+50, -1)

  arm C  bm25           recall@5 0.93 -> 0.70   -0.22   FAIL
  latency  median 0.05 ms -> 0.06 ms  1.19x  (reported only)

  paired  arm C  6 broke, 0 recovered of 6 questions that changed state  p=0.016 (alpha 0.05)  distinguishable from noise
  auto  lexical only: no embedding backend installed, so the dense arms are not gated. the `dense` extra (`pip install .[dense]`) adds them, offline after the first download

  10 counting answer(s) moved because the corpus grew, which is arithmetic, not a regression: 3 to 9 (6 added notes mention it), 4 to 24 (20 added notes mention it), 4 to 24 (20 added notes mention it)
  re-baseline deliberately if the new counts are the ones you want to hold

  6 of 46 dev questions regressed, 2 causes:
     2  near-duplicate dilution    6 documents added since the baseline sit above the gold note and share 58%, 58%, 58% of their words with it
     4  term flood                 12 added notes contain 71%, 71%, 71% of the question's words and answer none of it; the gold note is now at rank 18

  first failure:
    q-lexical-010  What did I write about legal and wants?
    6 documents added since the baseline sit above the gold note and share 58%, 58%, 58% of their words with it
    fix: dedupe on ingest, keeping the newest copy of a near-identical note
    basis: measured (a negative result from building this tool: collapsing near-identical threads after ranking did not recover recall)

  exit 1: retrieval regressed against the stored baseline. `trueline explain <id>` for one question.
```

One question, taken apart. The cause is named, the fix is named, and the fix says what it is based on:

```console
$ trueline --state .trueline-demo explain q-lexical-010 --folder demo/corpus-v2
trueline explain  q-lexical-010
  question  What did I write about legal and wants?
  answer    Log retention is 30 days, and legal wants 90.
  gold      d47be4111b3  'Log retention notes' (2024-02-27)
  baseline  pass  rank 1
  now       rank 7

  cause     near-duplicate dilution
  6 documents added since the baseline sit above the gold note and share 58%, 58%, 58% of their words with it
  fix       dedupe on ingest, keeping the newest copy of a near-identical note
  basis     measured: the ranking-time version of this fix was tried and failed: collapsing near-identical threads after ranking did not recover recall, so the fix has to happen before indexing
  source    a negative result from building this tool: collapsing near-identical threads after ranking did not recover recall

  ranked above the gold note:
    new  2026-12-19  Log retention notes
    new  2026-12-20  Log retention notes
    new  2026-12-21  Log retention notes
    new  2026-12-22  Log retention notes
    new  2026-12-23  Log retention notes
```

## Point it at your own notes

Four steps, no key:

```bash
pip install ".[docs]"     # the [docs] extra adds pypdf, for PDF input only
trueline --state .trueline init --folder ~/notes
trueline --state .trueline gate --folder ~/notes     # exits 1 when it regressed
git add .trueline && git commit -m "retrieval baseline"
```

It reads Markdown, plain text, HTML, `.docx`, PDF, source code and transcripts (`.vtt`, `.srt`). HTML and docx are parsed with the standard library; PDF needs the extra. The folder can be anything you keep notes or documents in, not just an Obsidian vault. Code files over 400 KB are reported as too big rather than indexed.

Two things to know before you trust it on your own corpus:

- **Commit `.trueline/` with the corpus.** The comparison only means something if the baseline is stored next to the notes it was built from. In CI the action reads the baseline from the base branch, so a pull request is compared against what is on `main`, not against a baseline the branch just regenerated.
- **A very small or very uniform corpus yields few questions.** `init` derives them from the notes, and a folder of near-identical notes yields few distinct ones. That is not a failure, it is the tool telling you there is little to test.

## What it can catch, and what it cannot

How small a change the gate can see is arithmetic on the question count, and the two guards count differently. Both rows are corpora this repository rebuilds: the demo from `demo/make_demo.py`, the large one from `tools/make_wide.py`.

| dev questions the lexical arm scores | one broken question | the aggregate guard (5%) fires at | the paired test fires at |
|---|---|---|---|
| 27 (61-note demo) | 3.7% | 2 questions | 5 one-way flips, p=0.031 |
| 242 (4,000 notes) | 0.4% | 13 questions | 5 one-way flips, p=0.031 |

One flip is p=0.500 whatever the size of the set, because the paired test asks only whether the
questions that changed state could be coin flips: it needs five one-way flips (p=0.031) before
it can fail anything, and no corpus size changes that. The aggregate guard moves with the size
instead, which is why `tools.show_gap` fails on the paired test at p=0.016 while the aggregate
passes at 2.0%.

The question set scales with the corpus: `regress.default_questions()` asks for one and a half questions per document, floored at 40 and capped at 1,000, so a 200-note corpus yields 148 questions and the 61-note demo 56 (46 dev, 10 sealed). 56 questions on 61 notes is a smoke test sized to run on every push, not a benchmark.

Read this before you rely on it:

- It scores **retrieval**, not answers. A passing gate says the right notes still surface, not that a generated answer would be good.
- The default gates **every arm the machine can run**: lexical plus dense and hybrid when an embedding backend is installed, lexical alone with a printed note when it is not. On a machine without one, a regression that only hurts the dense path still passes.
- The lexical gate is fast at scale. Measured here: 50,000 documents gate in 9.4 s cold and 5.4 s warm. The numbers and the profile are in [docs/benchmarks.md](docs/benchmarks.md).
- Counting questions are answered by **arithmetic** over the corpus, so when the corpus grows the counts move. The gate tells a count that moved because documents were added from one that moved for another reason, and only the second fails the build.
- When it cannot name a mechanism it prints `cause unclear` and the checks it ran, rather than inventing one.
- It says nothing about **latency, cost, or memory** except the median retrieval time it reports.
- **False alarms and the blind spot are measured.** Over 40 corpora and 240 benign edits, plus
  40 untouched controls, no corpus produced a false alarm (0 of 40, 95% upper bound 8.8%), and a
  change that breaks one to four of 291 questions passes: the paired test needs five one-way
  flips before it can fail anything. Both numbers, the guard-by-guard comparison and the raw
  records are in [docs/precision.md](docs/precision.md).
- Sometimes the move is correct. Then you re-baseline on purpose with `init --force`, and the diff of the baseline is the record of what changed.
- Where it sits next to existing tools, and what it will never catch, is in [docs/positioning.md](docs/positioning.md).

## What the recall number can reach

A recall number can only reach as far as its question set allows. When more notes contain every word of a question than there are places in the top five, the right note is in a tie, and no ranking can pick it: the retriever returns five of the tied notes and the question is a coin flip.

`python -m tools.ceiling --folder <corpus>` counts those questions, and [docs/ceiling.md](docs/ceiling.md) has the numbers for every corpus here. On the demo, 22 of the 27 scored questions can be decided by ranking and all 22 pass; the other five are ties among 12 notes that share a sentence. On the 4,000-note synthetic corpus, 204 of 242 are ties, because that generator reuses two-word subject names. So the low recall of the large corpora measures their question sets, not the retriever.

## Can it tell a good retriever from a bad one?

On the corpora above it cannot: every question a ranking can decide already passes, so the number moves with the question set rather than with the retriever. `tools/make_hard.py` builds a corpus where it does move. Forty projects, one long note per project holding that project's answer among nine hundred words of ordinary project notes, and one to six short notes per project that name the same project and field and answer nothing. Same forty questions, k=5:

| retriever | recall@5 |
|---|---|
| five notes at random | 0.03 |
| BM25 over whole notes, which is the gate's arm C | 0.60 |
| BM25 over 100-word windows of each note | 0.93 |

So the number separates a retriever from chance by 0.57, and it prices the "chunk long notes before indexing" rule at +0.33 on the same questions. `python -m tools.chunk_ablation --folder /tmp/hard` reproduces it, and the model behind the corpus is in [docs/ceiling.md](docs/ceiling.md).

## Answer quality, if you want it

Retrieval is what the gate decides. Whether the answer *reads* well is a different question, and it is a separate verb that the gate never calls:

```bash
trueline init --folder notes
trueline answers --folder notes --limit 40          # no model, no key
```

Without a model it reports three numbers from the retrieved context: how many questions it answered rather than refused, how many cited the note the answer came from, and how many contained the expected answer verbatim. On the demo corpus, the first forty dev questions, arm C:

```console
  40 dev questions, arm C, k=5
  answered rather than refused:   20/40
  cited the note the answer came from: 15/40  (0.38)
  answer text present verbatim:   17/40  (0.42)
```

`--judge` adds a model grading each answer against its context. It asks the endpoint at `TRUELINE_LLM_URL` whether a model answers there, defaulting to a local server; if none does, it refuses and names the variable in the error. That refusal is the point: the no-key promise belongs to the gate, and nothing in `init`, `run`, `gate` or `explain` can reach a model.

## Gate your own retriever

The built-in BM25 is the fast path, not the point. If you already have an index, point the gate at it and keep the diagnosis:

```bash
trueline init --folder notes --retriever mypkg.index:make_retriever
trueline gate --folder notes --retriever mypkg.index:make_retriever
```

`module:factory` is imported and called once; it returns any object with `search(query, k) -> [(doc_id, score), ...]`. The baseline records which retriever built it. A run with a different one stops before grading anything and exits 2 with the two names, because two retrievers are two instruments and their numbers are not comparable; exit 1 is kept for a corpus that actually moved. Two adapters are included and neither adds a dependency:

```python
from trueline_gate.retrievers import from_langchain, from_llamaindex

def make_retriever():
    return from_langchain(vectorstore.as_retriever(), id_of=lambda doc: doc.metadata["id"])

def make_retriever():
    return from_llamaindex(index.as_retriever(similarity_top_k=10))
```

They cannot know your corpus ids. If your documents carry no `id` or `source` in their metadata, pass `id_of` that maps back to the ids the gate's corpus uses, or every question will look like a miss.

The baseline records the median retrieval time per question and every gate prints the ratio. It is reported, not enforced, unless you ask: `trueline gate --folder notes --latency-factor 3` fails when the median triples. The default is advisory because timing on a shared runner is noisy, and a check that flaps is worse than no check.

## In CI

`action.yml` is a composite action. It installs the package from its own checkout, runs the gate, and exposes `verdict` and `exit-code`.

```yaml
- uses: actions/checkout@v4
- uses: actions/setup-python@v5
  with: { python-version: "3.11" }
- uses: phanindrasai27/trueline@v1.3.0
  with:
    folder: notes          # what to index
    state: .trueline       # where the baseline lives, committed
    tolerance: "0.05"      # how much recall may drop before it fails
    fail-on-regression: "true"
```

If you built the baseline with `--exclude`, use an action revision that supports
`exclude` and add it under `with`. Give the same patterns, one per line,
without shell quotes. For example, for `--exclude 'archive/*' --exclude '*/drafts/*'`:

```yaml
    exclude: |
      archive/*
      */drafts/*
```

A different set of patterns stops the action with exit code 2, even when
`fail-on-regression` is false.

`verdict` is `pass`, `fail` or `error`, and it is written even when the step fails, so you can comment on a pull request instead of only blocking it. `error` means the gate could not run, which is not a regression: `exit-code` is `2` when the tool refuses a configuration (the `--exclude` patterns differ from the ones the baseline was built with, or the run's `k` differs from the baseline's), `3` when the base ref, or its `state/baseline.json`, is not in the checkout, and the tool's own exit code for anything else. The baseline is a file, and committing it is what makes the comparison mean anything.

On a branch the checkout contains the corpus change, so a baseline the branch regenerated would compare the corpus against itself and pass, which is the tool failing in its primary use case. The baseline has to come from the branch the change is going into:

```bash
trueline gate --folder notes --baseline-ref origin/main
```

The action passes `origin/<base branch>` automatically on pull requests, and fails closed when it cannot read it. `tests/test_pr_baseline.py` builds a real repository and asserts both halves.

## Let the agent gate itself

<!-- mcp-name: io.github.phanindrasai27/trueline (the official MCP Registry reads this line to prove the PyPI package is ours) -->

The natural user of this is a coding agent: it changes a chunker and has no way to know whether that made retrieval worse. So four of the five verbs are MCP tools, and an agent can check before it opens a pull request.

```bash
pip install '.[mcp]'     # from the clone, for the MCP server
trueline-mcp          # MCP over stdio, four tools, no model
```

Each tool shells out to the same CLI, so the MCP answer is the CLI answer; there is no second implementation to drift. Client configuration for Claude Code and Cursor, and a worked run where an agent gates a corpus, sees the failure and reads the cause, are in [docs/mcp.md](docs/mcp.md).

The server is listed in the official MCP Registry as `io.github.phanindrasai27/trueline`, and on [Glama](https://glama.ai/mcp/servers/phanindrasai27/trueline), where the tool definitions can be read and the server tried in a browser before installing anything.

The verdict also goes where the reviewer is:

```bash
trueline init --folder notes
trueline gate --folder notes --report gate.md     # a pull request comment
trueline gate --folder notes --report gate.html   # a dark page, one file, no scripts
```

Both are written from the same run as the terminal output, so they cannot disagree. [docs/ci-report.md](docs/ci-report.md) has the workflow that posts the comment and keeps the page as an artifact.

## pip install trueline installed something else

That is the other project. `trueline` on PyPI is a dormant spec-driven-development tool for Claude Code, published since July 2026, and it also ships a `trueline` command. This package is **`trueline-gate`**, so the install is by that name:

```bash
pip uninstall trueline
# then install this package with the command in the install section at the top of this page
trueline --version
```

If `trueline --version` prints a version and `trueline gate --help` lists the gate, you have the right one. If it offers to initialise a spec directory, you have the other one.

## What this is not

It is not a new retrieval method, and it is not a paper. While building it, four of the ideas it started
from turned out to be already published: a cross-encoder's bias toward older passages, the tax that
reciprocal-rank fusion pays on a corpus with one dominant arm, the difficulty of routing between
retrievers, and temporal drift in a fixed question set. What is left is a harness, an audit of what was
already known, and two negative results worth keeping: collapsing near-identical threads after ranking
does not recover recall, and a percentage threshold does not catch a change that breaks a handful of
questions.

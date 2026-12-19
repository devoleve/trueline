# trueline

[![test](https://github.com/phanindrasai27/trueline/actions/workflows/test.yml/badge.svg)](https://github.com/phanindrasai27/trueline/actions/workflows/test.yml)
[![retrieval gate](https://github.com/phanindrasai27/trueline/actions/workflows/retrieval-gate.yml/badge.svg)](https://github.com/phanindrasai27/trueline/actions/workflows/retrieval-gate.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://github.com/phanindrasai27/trueline/blob/main/pyproject.toml)
[![no dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)](https://github.com/phanindrasai27/trueline/blob/main/pyproject.toml)

You change a chunker, re-import a folder, or add a week of meeting notes, and search gets quietly worse. No error, no failing test, nothing in the logs. The first you hear about it is someone who could not find a note they know exists.

**Trueline answers "did my last change make retrieval worse", not "how good is my retrieval".** It records a baseline of the questions your corpus can answer, re-runs the same questions on every change, and exits 1 with the cause and the fix when one stops working. No key, no model, no network.

## Why a percentage threshold is not enough

4,000 notes, 464 questions of which 375 are dev, 181 with an answer that currently comes back. Five notes get flooded with short notes repeating their words, the shape an index dump leaves behind. Six questions stop working. Recall falls 4.0%.

A 5% threshold passes that change. It is under tolerance, and the average moved by less than the number someone picked. `python -m tools.show_gap` reproduces it, and prints both verdicts:

```console
6 of 375 dev questions regressed, 1 causes:
   6  tag list    8 added notes are shorter than half the gold note and carry 2 of the question's terms, ...

aggregate guard (5% tolerance): drop +0.010 -> pass
paired test (alpha 0.05):       p=0.016 -> FAIL
```

The decision is two guards, and either one fails the build:

- **the paired test**: McNemar's exact test on the questions that changed state. If the change were noise, each flip would be a coin, so six flips one way and none the other is not noise;
- **the aggregate**: a drop in recall beyond `--tolerance` (5% by default), which catches a broad shallow slide that never reaches significance on any single question.

A question that flips is evidence, not a verdict. If neither guard fires, the gate passes and prints a warning naming what flipped, because one flip out of twenty is exactly what noise looks like. That is the whole idea: a threshold asks whether the average moved enough, a test asks whether the change is distinguishable from chance on the same questions, and the gate uses both.

The corpus generator behind that example is in the repo (`tools/make_wide.py`): synthetic, fixed seed, a stated model of what a corpus is. The numbers above are from a run.

## Four commands

```console
$ trueline init --folder notes          # build the question set, store a baseline
$ trueline gate --folder notes          # compare, name the cause, exit 1 on a regression
$ trueline run --folder notes           # every arm this machine can run, one verdict
```

Or the whole demo from a bare clone, with nothing installed but Python 3.10 and up:

```console
$ make demo-gate
```

When a question breaks, the gate prints its id, and `trueline explain <id> --folder notes`
takes that one apart. The ids are derived from your corpus, so the id to paste is the one
the gate printed rather than one from this page.

```bash
# the released wheel, straight from the GitHub Release (no account, no token)
pip install https://github.com/phanindrasai27/trueline/releases/download/v1/trueline_gate-0.2.0-py3-none-any.whl

# or from source, at the same tag
git clone --branch v1 https://github.com/phanindrasai27/trueline && cd trueline && pip install .
```

When it is published the package name will be **`trueline-gate`, not `trueline`**: there is
an unrelated, dormant `trueline` on PyPI (a spec-driven-development tool for Claude Code),
and `pip install trueline` gets you that one, along with a `trueline` command of its own.
Until the first release, install from the repo as above; see
[the troubleshooting note](#pip-install-trueline-installed-something-else).

## What it does not do

It does not look at answers. Every verdict is about retrieval: whether the note that answers a question still comes back in the top five. `trueline answers` is a separate verb for answer quality, and no verdict depends on it. It does not need a model, and it will not tell you a corpus is *good*, only that a change did or did not make it worse.

## Let the agent gate itself

The natural user of this is a coding agent: it changes a chunker, and it has no way to know
whether that made retrieval worse. So four of the five verbs are MCP tools, and an agent can check
before it opens a pull request.

```bash
pip install '.[mcp]'     # from the clone, for the MCP server
trueline-mcp          # MCP over stdio, four tools, no model
```

Each tool shells out to the same CLI, so the MCP answer is the CLI answer; there is no
second implementation to drift. Client configuration for Claude Code and Cursor, and a
worked run where an agent gates a corpus, sees the failure and reads the cause, are in
[docs/mcp.md](docs/mcp.md). That worked run is `python -m tools.mcp_demo`, which drives the
real server over stdio with the real client SDK.

## The verdict where the reviewer is

```bash
trueline init --folder notes
trueline gate --folder notes --report gate.md     # a pull request comment
trueline gate --folder notes --report gate.html   # a dark page, one file, no scripts
```

Both are written from the same run as the terminal output, so they cannot disagree. The
GitHub Action takes the same path (`report:` input), and
[docs/ci-report.md](docs/ci-report.md) has the workflow that posts the comment and keeps
the page as an artifact.

## The numbers, from runs in this repo

Demo corpora, `python demo/make_demo.py`: 61 dated notes, then the same journal six weeks later after an import added 50 documents and deleted one.

| corpus | documents | recall@5 | gate | what it named |
|---|---|---|---|---|
| `demo/corpus-v1`, the baseline | 61 | 1.00 | exit 0 | nothing moved |
| `demo/corpus-v2`, after the bad import | 110 | 0.91 → 0.81 | exit 1 | 2 of 42 dev questions regressed, cause near-duplicate dilution. Two flips give p=0.250, so the aggregate guard is what fails this one. Run it with `--tolerance 1.0` and it passes with a warning naming the flips, which is the behaviour the two guards are for |
| `fixtures/quotes` → `fixtures/quotes-imported`, a second corpus shape | 24 → 72 | 1.00 → 0.86 | exit 1 | 2 of 22 dev questions regressed: one is the tag note outranking the gold note, and one is `unclear`, which the tool prints rather than guessing |

`fixtures/quotes`, a second shape: 24 short notes with no identifiers and no dates, 17 questions (11 dev, 6 sealed), recall@5 1.00, exit 0. The imported variant adds one tag note and one summary note per source note: recall falls to 0.86, exit 1, cause `unclear`, and the tool says so rather than guessing.

Four arms, one corpus, one question set: `trueline run --folder <corpus> --full` prints the table for
whatever corpus you point it at, and that is the only place those numbers live. There is no committed
full-arm table in this README because the corpus it would describe is not in the repo, and a number
without its corpus is not a measurement.

## Point it at your own notes

Four steps, no key:

```bash
pip install ".[docs]"     # the [docs] extra adds pypdf, for PDF input only
trueline --state .trueline init --folder ~/notes
trueline --state .trueline gate --folder ~/notes     # exits 1 when it regressed
git add .trueline && git commit -m "retrieval baseline"
```

It reads Markdown, plain text, HTML, `.docx` and PDF; HTML and docx are parsed with the standard library, PDF needs the extra. The folder can be anything you keep notes or documents in, not just an Obsidian vault.

Two things to know before you trust it on your own corpus:

- Commit `.trueline/` with the corpus. The comparison only means something if the baseline is stored next to the notes it was built from. In CI the action reads the baseline from the base branch, so a pull request is compared against what is on `main`, not against a baseline the branch just regenerated.

If your corpus is very small or very uniform, `init` may produce few questions (it derives them from the notes, and a folder of near-identical notes yields few distinct ones). That is not a failure, it is the tool telling you there is little to test. The README does not pretend there is a way around it.

## What it does not check

Read this before you rely on it.

- It scores **retrieval**, not answers. The questions are generated by rule, so a passing gate says the right notes still surface, not that a generated answer would be good.
- The default gates **every arm the machine can run**, which is lexical plus dense and hybrid when an embedding backend is installed, and lexical alone with a printed note when it is not. On a machine without one, a regression that only hurts the dense path still passes.
- **The lexical gate is fast at scale.** Measured here: the 4,000-document corpus `tools.make_wide` builds gates in about 1.3s warm and 2.5s cold, and 50,000 documents in 5.0s warm and 9.1s cold. Those are `--fast` numbers; the dense arms are not in them.
- The decision is a **paired per-question test**: questions that changed state are treated as coin flips under the null (McNemar's exact test, alpha 0.05), so the gate asks whether the change is distinguishable from noise on the same questions. A 5% aggregate drop is kept as a second guard. The question set scales with the corpus: `regress.default_questions()` asks for half the document count, floored at 40 and capped at 1,000, and the per-family caps then decide what is actually generated, which is up to 30 questions below about 200 documents and more above it. The demo gets 25 questions, `examples/team-notes` 24, and the 4,000-document corpus 464. On the demo and fixture corpora the aggregate guard is the one that fires: one flip is p=0.500. On the wide synthetic corpus the paired test earns its place, and `python -m tools.show_gap` reproduces it: six of 205 dev questions break, recall drops 4.0%, which is under the 5% tolerance, and the paired test fails the gate at p=0.016.
- It says nothing about **latency, cost, or memory**.
- Counting questions are answered by **arithmetic** over the corpus, so when the corpus grows the counts move. The gate distinguishes a count that moved because documents were added from one that moved for another reason, and only the second fails the build.
- When it cannot name a mechanism it prints `unclear` rather than inventing one. The second corpus shape above is that case.
- 51 questions on 61 notes is a smoke test, not a benchmark. It is sized to run on every push.
- Sometimes the move is correct. Then you re-baseline on purpose with `init --force`, and the diff of the baseline is the record of what changed.
- Where it sits next to existing tools, and what it will never catch, is in [docs/positioning.md](docs/positioning.md).

## Answer quality, if you want it

Retrieval is what the gate decides. Whether the answer *reads* well is a different
question, and it is a separate verb that the gate never calls:

```bash
trueline init --folder notes
trueline answers --folder notes --limit 40          # no model, no key
```

Without a model it reports three numbers from the retrieved context: how many questions it
answered rather than refused, how many cited the note the answer came from, and how many
contained the expected answer verbatim. On the demo corpus, twelve dev questions, arm C:

```console
  12 dev questions, arm C, k=5
  answered rather than refused:   5/12
  cited the note the answer came from: 5/12  (0.42)
  answer text present verbatim:   5/12  (0.42)
```
`--judge` adds a model grading each answer against its context. It asks the endpoint at
`TRUELINE_LLM_URL` whether a model answers there, defaulting to a local server; if none
does, it refuses and names the variable in the error. That refusal is the point: the no-key
promise belongs to the gate, and nothing in `init`, `run`, `gate` or `explain` can reach a
model.

## Gate your own retriever

The built-in BM25 is the fast path, not the point. If you already have an index, point the
gate at it and keep the diagnosis:

```bash
trueline init --folder notes --retriever mypkg.index:make_retriever
trueline gate --folder notes --retriever mypkg.index:make_retriever
```

`module:factory` is imported and called once; it returns any object with
`search(query, k) -> [(doc_id, score), ...]`. The baseline records which retriever built it.
A run with a different one stops before grading anything and exits 2 with the two names,
because two retrievers are two instruments and their numbers are not comparable; exit 1 is
kept for a corpus that actually moved.

Two adapters are included, and neither adds a dependency: they take an object you already
have and duck-type it.

```python
from trueline_gate.retrievers import from_langchain, from_llamaindex

# LangChain: anything with invoke() or get_relevant_documents()
# the id mapping is yours, because LangChain returns documents, not ids
def make_retriever():
    return from_langchain(vectorstore.as_retriever(), id_of=lambda doc: doc.metadata["id"])

# LlamaIndex: anything with retrieve()
def make_retriever():
    return from_llamaindex(index.as_retriever(similarity_top_k=10))
```

What the adapters cannot do for you: they do not know your corpus ids. If your documents
carry no `id` or `source` in their metadata, pass `id_of` that maps back to the ids the
gate's corpus uses, or every question will look like a miss.

## Latency

The baseline records the median retrieval time per question, and every gate prints the
ratio. It is reported, not enforced, unless you ask:

```bash
trueline init --folder notes
trueline gate --folder notes --latency-factor 3     # fail when the median triples
```

The default is advisory because timing on a shared runner is noisy, and a check that flaps
is worse than no check. The tolerance is set from a measured noise floor rather than a
round number: twelve runs of the same corpus on this box gave a coefficient of variation
of 2.3% on the 61-note demo corpus and 3.6% on the 4,000-note one, with a max/min spread
of 1.07x and 1.14x; with four busy cores competing it was 1.11x. A factor of 3 is about 2.6x
the worst observed spread, which is where the recommendation comes from.

## What a red gate looks like

Real output, from the command `make demo-gate` runs. Nothing is edited for length: the
latency line and the `auto` line are part of it.

```console
$ trueline --state .trueline-demo gate --folder demo/corpus-v2
trueline gate  demo/corpus-v2
  baseline 2026-12-19T00:24  61 docs  digest 61b4aec97a42
  now      110 docs  digest c21d92dc7c2e  (+50, -1)

  arm C  bm25           recall@5 0.91 -> 0.81   -0.10   FAIL
  latency  median 0.03 ms -> 0.03 ms  1.19x  (reported only)

  paired  arm C  2 broke, 0 recovered of 2 questions that changed state  p=0.250 (alpha 0.05)  not distinguishable from noise; the aggregate guard is what failed this run
  no dense baseline stored: run `trueline init --full` once on the model you trust, then gate --full compares against it

  10 counting answer(s) moved because the corpus grew, which is arithmetic, not a regression: 4 to 24 (20 added notes mention it), 4 to 24 (20 added notes mention it), 9 to 15 (6 added notes mention it)
  re-baseline deliberately if the new counts are the ones you want to hold

  2 of 42 dev questions regressed, 1 causes:
     2  near-duplicate dilution    6 documents added since the baseline sit above the gold note and share 58%, 58%, 58% of their words with it

  first failure:
    q-lexical-009  What did I write about legal and wants?
    6 documents added since the baseline sit above the gold note and share 58%, 58%, 58% of their words with it
    fix: dedupe on ingest, keeping the newest copy of a near-identical note
    basis: measured (a negative result from building this tool: collapsing near-identical threads after ranking did not recover recall)

  exit 1: retrieval regressed against the stored baseline. `trueline explain <id>` for one question.
```

When a question breaks, the gate prints its id, and `trueline explain <id> --folder notes`
takes that one apart. On the demo corpus:

```console
$ trueline --state .trueline-demo explain q-lexical-002 --folder demo/corpus-v2
trueline explain  q-lexical-002
  question  What did I write about order-91455 and reordered?
  answer    Reordered the SSDs, ORDER-91455, two units this time.
  gold      d151a56c3ef  'Order 91455' (2026-05-06)
  baseline  pass  rank 1
  now       rank 1

  cause     unclear
  checked 0 added documents above the gold note: none shares half its words with it, none carries 60% of the question's words, none is twice its length
  fix       none yet: the cause is not one this tool can name
  basis     protocol: no rule fired. What was checked is printed with the failure, so the next step is a measurement, not a guess
  source    none
```

## What it does not do

It does not look at answers. Every verdict is about retrieval: whether the note that answers a question still comes back in the top five. `trueline answers` is a separate verb for answer quality, and no verdict depends on it. It does not need a model, and it will not tell you a corpus is *good*, only that a change did or did not make it worse.

## Let the agent gate itself

The natural user of this is a coding agent: it changes a chunker, and it has no way to know
whether that made retrieval worse. So four of the five verbs are MCP tools, and an agent can check
before it opens a pull request.

```bash
pip install '.[mcp]'     # from the clone, for the MCP server
trueline-mcp          # MCP over stdio, four tools, no model
```

Each tool shells out to the same CLI, so the MCP answer is the CLI answer; there is no
second implementation to drift. Client configuration for Claude Code and Cursor, and a
worked run where an agent gates a corpus, sees the failure and reads the cause, are in
[docs/mcp.md](docs/mcp.md). That worked run is `python -m tools.mcp_demo`, which drives the
real server over stdio with the real client SDK.

## The verdict where the reviewer is

```bash
trueline init --folder notes
trueline gate --folder notes --report gate.md     # a pull request comment
trueline gate --folder notes --report gate.html   # a dark page, one file, no scripts
```

Both are written from the same run as the terminal output, so they cannot disagree. The
GitHub Action takes the same path (`report:` input), and
[docs/ci-report.md](docs/ci-report.md) has the workflow that posts the comment and keeps
the page as an artifact.

## The numbers, from runs in this repo

Demo corpora, `python demo/make_demo.py`: 61 dated notes, then the same journal six weeks later after an import added 50 documents and deleted one.

| corpus | documents | recall@5 | gate | what it named |
|---|---|---|---|---|
| `demo/corpus-v1`, the baseline | 61 | 1.00 | exit 0 | nothing moved |
| `demo/corpus-v2`, after the bad import | 110 | 0.91 → 0.81 | exit 1 | 2 of 42 dev questions regressed, cause near-duplicate dilution. Two flips give p=0.250, so the aggregate guard is what fails this one. Run it with `--tolerance 1.0` and it passes with a warning naming the flips, which is the behaviour the two guards are for |
| `fixtures/quotes` → `fixtures/quotes-imported`, a second corpus shape | 24 → 72 | 1.00 → 0.86 | exit 1 | 2 of 22 dev questions regressed: one is the tag note outranking the gold note, and one is `unclear`, which the tool prints rather than guessing |

`fixtures/quotes`, a second shape: 24 short notes with no identifiers and no dates, 17 questions (11 dev, 6 sealed), recall@5 1.00, exit 0. The imported variant adds one tag note and one summary note per source note: recall falls to 0.86, exit 1, cause `unclear`, and the tool says so rather than guessing.

Four arms, one corpus, one question set: `trueline run --folder <corpus> --full` prints the table for
whatever corpus you point it at, and that is the only place those numbers live. There is no committed
full-arm table in this README because the corpus it would describe is not in the repo, and a number
without its corpus is not a measurement.

## Point it at your own notes

Four steps, no key:

```bash
pip install ".[docs]"     # the [docs] extra adds pypdf, for PDF input only
trueline --state .trueline init --folder ~/notes
trueline --state .trueline gate --folder ~/notes     # exits 1 when it regressed
git add .trueline && git commit -m "retrieval baseline"
```

It reads Markdown, plain text, HTML, `.docx` and PDF; HTML and docx are parsed with the standard library, PDF needs the extra. The folder can be anything you keep notes or documents in, not just an Obsidian vault.

Two things to know before you trust it on your own corpus:

- Commit `.trueline/` with the corpus. The comparison only means something if the baseline is stored next to the notes it was built from. In CI the action reads the baseline from the base branch, so a pull request is compared against what is on `main`, not against a baseline the branch just regenerated.

If your corpus is very small or very uniform, `init` may produce few questions (it derives them from the notes, and a folder of near-identical notes yields few distinct ones). That is not a failure, it is the tool telling you there is little to test. The README does not pretend there is a way around it.

## What it does not check

Read this before you rely on it.

- It scores **retrieval**, not answers. The questions are generated by rule, so a passing gate says the right notes still surface, not that a generated answer would be good.
- The default gates **every arm the machine can run**, which is lexical plus dense and hybrid when an embedding backend is installed, and lexical alone with a printed note when it is not. On a machine without one, a regression that only hurts the dense path still passes.
- **The lexical gate is fast at scale.** Measured here: the 4,000-document corpus `tools.make_wide` builds gates in about 1.3s warm and 2.5s cold, and 50,000 documents in 5.0s warm and 9.1s cold. Those are `--fast` numbers; the dense arms are not in them.
- The decision is a **paired per-question test**: questions that changed state are treated as coin flips under the null (McNemar's exact test, alpha 0.05), so the gate asks whether the change is distinguishable from noise on the same questions. A 5% aggregate drop is kept as a second guard. The question set scales with the corpus: `regress.default_questions()` asks for half the document count, floored at 40 and capped at 1,000, and the per-family caps then decide what is actually generated, which is up to 30 questions below about 200 documents and more above it. The demo gets 25 questions, `examples/team-notes` 24, and the 4,000-document corpus 464. On the demo and fixture corpora the aggregate guard is the one that fires: one flip is p=0.500. On the wide synthetic corpus the paired test earns its place, and `python -m tools.show_gap` reproduces it: six of 205 dev questions break, recall drops 4.0%, which is under the 5% tolerance, and the paired test fails the gate at p=0.016.
- It says nothing about **latency, cost, or memory**.
- Counting questions are answered by **arithmetic** over the corpus, so when the corpus grows the counts move. The gate distinguishes a count that moved because documents were added from one that moved for another reason, and only the second fails the build.
- When it cannot name a mechanism it prints `unclear` rather than inventing one. The second corpus shape above is that case.
- 51 questions on 61 notes is a smoke test, not a benchmark. It is sized to run on every push.
- Sometimes the move is correct. Then you re-baseline on purpose with `init --force`, and the diff of the baseline is the record of what changed.
- Where it sits next to existing tools, and what it will never catch, is in [docs/positioning.md](docs/positioning.md).

## Answer quality, if you want it

Retrieval is what the gate decides. Whether the answer *reads* well is a different
question, and it is a separate verb that the gate never calls:

```bash
trueline init --folder notes
trueline answers --folder notes --limit 40          # no model, no key
```

Without a model it reports three numbers from the retrieved context: how many questions it
answered rather than refused, how many cited the note the answer came from, and how many
contained the expected answer verbatim. On the demo corpus, twelve dev questions, arm C:

```console
  12 dev questions, arm C, k=5
  answered rather than refused:   5/12
  cited the note the answer came from: 5/12  (0.42)
  answer text present verbatim:   5/12  (0.42)
```
`--judge` adds a model grading each answer against its context. It asks the endpoint at
`TRUELINE_LLM_URL` whether a model answers there, defaulting to a local server; if none
does, it refuses and names the variable in the error. That refusal is the point: the no-key
promise belongs to the gate, and nothing in `init`, `run`, `gate` or `explain` can reach a
model.

## Gate your own retriever

The built-in BM25 is the fast path, not the point. If you already have an index, point the
gate at it and keep the diagnosis:

```bash
trueline init --folder notes --retriever mypkg.index:make_retriever
trueline gate --folder notes --retriever mypkg.index:make_retriever
```

`module:factory` is imported and called once; it returns any object with
`search(query, k) -> [(doc_id, score), ...]`. The baseline records which retriever built it.
A run with a different one stops before grading anything and exits 2 with the two names,
because two retrievers are two instruments and their numbers are not comparable; exit 1 is
kept for a corpus that actually moved.

Two adapters are included, and neither adds a dependency: they take an object you already
have and duck-type it.

```python
from trueline_gate.retrievers import from_langchain, from_llamaindex

# LangChain: anything with invoke() or get_relevant_documents()
# the id mapping is yours, because LangChain returns documents, not ids
def make_retriever():
    return from_langchain(vectorstore.as_retriever(), id_of=lambda doc: doc.metadata["id"])

# LlamaIndex: anything with retrieve()
def make_retriever():
    return from_llamaindex(index.as_retriever(similarity_top_k=10))
```

What the adapters cannot do for you: they do not know your corpus ids. If your documents
carry no `id` or `source` in their metadata, pass `id_of` that maps back to the ids the
gate's corpus uses, or every question will look like a miss.

## Latency

The baseline records the median retrieval time per question, and every gate prints the
ratio. It is reported, not enforced, unless you ask:

```bash
trueline init --folder notes
trueline gate --folder notes --latency-factor 3     # fail when the median triples
```

The default is advisory because timing on a shared runner is noisy, and a check that flaps
is worse than no check. The tolerance is set from a measured noise floor rather than a
round number: twelve runs of the same corpus on this box gave a coefficient of variation
of 2.3% on the 61-note demo corpus and 3.6% on the 4,000-note one, with a max/min spread
of 1.07x and 1.14x; with four busy cores competing it was 1.11x. A factor of 3 is about 2.6x
the worst observed spread, which is where the recommendation comes from.

## What a red gate looks like

Real output, from the command `make demo-gate` runs. Nothing is edited for length: the
latency line and the `auto` line are part of it.

```console
$ trueline --state .trueline-demo gate --folder demo/corpus-v2
trueline gate  demo/corpus-v2
  baseline 2026-12-19T00:24  61 docs  digest 61b4aec97a42
  now      110 docs  digest c21d92dc7c2e  (+50, -1)

  arm C  bm25           recall@5 0.91 -> 0.81   -0.10   FAIL
  latency  median 0.03 ms -> 0.03 ms  1.19x  (reported only)

  paired  arm C  2 broke, 0 recovered of 2 questions that changed state  p=0.250 (alpha 0.05)  not distinguishable from noise; the aggregate guard is what failed this run
  no dense baseline stored: run `trueline init --full` once on the model you trust, then gate --full compares against it

  10 counting answer(s) moved because the corpus grew, which is arithmetic, not a regression: 4 to 24 (20 added notes mention it), 4 to 24 (20 added notes mention it), 9 to 15 (6 added notes mention it)
  re-baseline deliberately if the new counts are the ones you want to hold

  2 of 42 dev questions regressed, 1 causes:
     2  near-duplicate dilution    6 documents added since the baseline sit above the gold note and share 58%, 58%, 58% of their words with it

  first failure:
    q-lexical-009  What did I write about legal and wants?
    6 documents added since the baseline sit above the gold note and share 58%, 58%, 58% of their words with it
    fix: dedupe on ingest, keeping the newest copy of a near-identical note
    basis: measured (a negative result from building this tool: collapsing near-identical threads after ranking did not recover recall)

  exit 1: retrieval regressed against the stored baseline. `trueline explain <id>` for one question.
```

When a question breaks, the gate prints its id, and `trueline explain <id> --folder notes`
takes that one apart. The ids are derived from your corpus, so the id to paste is the one
the gate printed rather than one from this page. On the demo corpus:

```console
$ trueline --state .trueline-demo explain q-lexical-009 --folder demo/corpus-v2
trueline explain  q-lexical-009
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

## Run it by hand

```bash
python demo/make_demo.py
trueline --state demo/.trueline init --folder demo/corpus-v1
trueline --state demo/.trueline gate --folder demo/corpus-v2   # exits 1
```

`make demo-gate` is those commands plus the passing gate in between, with `--force` so it can be run twice.

## What CI proves

Three workflows run on this repository.

- `retrieval-gate`. The `demo` job installs the package, runs the test suite, gates the demo corpus (must pass), gates the corpus that moved (must exit 1), reads a baseline from the base branch on a pull request (must exit 1 and must name where the baseline came from), and runs the composite action twice, once where the corpus did not move and once where it did. The `dense` job runs on pull requests only because it downloads an embedding model: it asserts the backend is fastembed and that torch is absent, then baselines and gates with `--full`.
- `test`. Two jobs. A matrix runs the test suite and the demo gate on Python 3.10, 3.11, 3.12 and 3.13, which is what caught the supported floor being wrong. The same job builds a synthetic vault, ingests it, runs every arm the runner can, and renders the results page.
- `release`. Builds the wheel and the sdist, runs `twine check`, installs the wheel into a clean virtualenv and runs the demo gate from it, then leaves the artifacts. Publishing to PyPI is a separate job behind a tag or a manual dispatch, and it needs a trusted publisher configured on PyPI first, which is why it has not run.

What is proven by a check rather than by inspection: that the gate fails on a corpus that moved (three tests and three workflow steps assert it, and those assertions have failed here for real, which is how two of this repo's defects were found), that a pull request compares against the base branch rather than against itself (`tests/test_pr_baseline.py` builds a real repository and asserts both halves), and that the embedding path really is fastembed on the runner.

Some commits in the history have red runs. They are the commits that were being diagnosed at the time and each is fixed in a later commit; the current heads are green.

## A pull request, not a working copy

On a branch the checkout contains the corpus change. If the branch also carries a regenerated baseline, the gate compares the new corpus against itself and passes, which is the tool failing in its primary use case. So the baseline has to come from the branch the change is going into:

```bash
trueline gate --folder notes --baseline-ref origin/main
```

`tests/test_pr_baseline.py` builds a real repository with a main branch and a pull-request branch that moved the corpus and the baseline together, and asserts both halves: against its own baseline the gate passes, and against `main` it fails. The action passes `origin/<base branch>` automatically on pull requests.

## What it reads

Markdown, plain text, HTML, `.docx`, PDF, source code and transcripts (`.vtt`, `.srt`).
HTML and docx are parsed with the standard library; PDF needs one optional dependency.
Transcripts lose their cue numbers and timings and keep who said what, because a
transcript cut into two-second cues is not retrieval evidence.

Each format has a fixture in this repo and a measured question count, so the claim is a
number rather than an adjective:

| fixture | documents | questions the gate derives | dev / sealed |
|---|---|---|---|
| `fixtures/code` (Python, JS, Go, Rust, SQL, shell) | 6 | 11 | 10 / 1 |
| `fixtures/transcripts` (three standups, three speakers each) | 3 | 11 | 10 / 1 |
| `fixtures/pdf` (two printed runbooks) | 2 | 7 | 7 / 0 |
| `fixtures/quotes` (a second shape: short notes, no dates in prose) | 24 | 25 | 22 / 3 |

`python -m tools.make_formats` regenerates the first three from a fixed seed; the numbers
above are what `trueline init --folder <fixture>` prints, and `tests/test_regress.py` pins
them so they cannot drift silently. Code files over 400 KB are
reported as too big rather than indexed, because generated and minified files add noise
rather than evidence.

```bash
pip install ".[docs]"     # pypdf, for PDF only
```

When it is missing, the PDFs are skipped with one line naming the install, not a traceback and not silence. Extraction quality is measured rather than assumed, against `pdftotext` as the reference:

| Document | chars (ours / pdftotext) | word F1 | share of reference words recovered |
|---|---|---|---|
| arXiv paper, 12 pages, two columns | 100,450 / 100,719 | 0.980 | 0.986 |
| a generated report, 8 pages | 15,686 / 15,873 | 0.966 | 0.968 |
| a generated plan, 10 pages | 23,900 / 23,777 | 0.967 | 0.960 |

`python tools/measure_extraction.py file.pdf` reproduces it.

## Does it fire when it should?

The demo shows one bad import, which proves the gate can fire. What it does not show is precision: whether the gate stays quiet on changes that are fine. That needs a corpus and a set of benign edits large enough to be worth measuring, and this repo does not have one, so there is no precision number here rather than a number without a script behind it.

## How far it scales

Measured on one 1 vCPU box, `gate --fast` on an unchanged corpus, so the numbers are the
lexical path with no embeddings:

| documents | init | gate, cold (re-parses) | gate, warm (nothing changed) |
|---|---|---|---|
| 61 (demo) | 1.5 s | 0.5 s | 0.5 s |
| 1,000 | 0.7 s | 0.5 s | 0.5 s |
| 10,000 | 2.8 s | 1.5 s | 1.3 s |
| 50,000 | 13.6 s | 9.4 s | 5.4 s |

Getting there took three fixes and they are in `docs/benchmarks.md` with the profile
behind them: a quadratic set rebuild in `gate` (a 50,000 document gate took minutes
before), a pure-Python scoring loop replaced by an inverted index plus numpy (41x at 4,000
documents, 61x at 50,000), and an
incremental manifest so an unchanged folder reuses the last parse.

What this machine cannot do: 200,000 documents. 796 MB of notes is killed during ingest on
this box (its memory is stated once, in `docs/benchmarks.md`), so 50,000 is the largest size
measured and quoted here.

Time is not the only limit, and at scale it is not the interesting one. Statistical power
is: on the 10,000 note corpus BM25 scores 0.26 recall@5, so most questions already fail at
the baseline and a regression has little room to fall into. The gate says so itself when
the baseline's own recall is below half, because a gate with no headroom is a gate that
cannot see much.


How the pieces fit, and which file owns which mechanism: `docs/architecture.md`.

## The prescription is the point

Every eval tool prints a score. A score does not tell you what to change. This does, from the failure itself:

| What the numbers show | What it says |
|---|---|
| counting questions fail while every ranked arm is near zero | no ranked list can count. Route counting to a scan over the corpus. |
| added notes share most of their words with the note that answers the question | dedupe on ingest, keeping the newest copy |
| added notes share the question's words and answer nothing | strip repeated scaffolding before indexing |
| missed notes are more than twice the median length | chunk before indexing |
| the count moved from 3 to 9 | the corpus now says 9. Re-baseline deliberately, or stop importing copies |
| the note is gone | restore it, or retire the question |

Each rule prints its basis, so you can weigh it: `measured` comes with the number from a run in this repo, and the rule table records that the ablation runs behind those numbers are not shipped here, `hypothesis` says the fix is plausible and untested, `protocol` says the corpus moved and that is not a retrieval claim. When no rule fires the tool prints `cause unclear` and the checks it ran, because a guessed fix is worse than an honest unknown.

## What the gate runs, and what it leaves out

The gate runs BM25 and the counting tool. Both are pure Python and deterministic, which is what makes them safe to run on every push in about a second.

The dense and hybrid arms run whenever the machine has an embedding backend; rerank is reachable through `run --full` and is not part of the gate. This repository's own CI job installs the backend for the gate workflow and not for the fast matrix job, which is why the demo transcript shows the lexical arm alone. On a machine with no backend the gate says so and grades what it can run.

## In CI: the action

`action.yml` is a composite action. It installs the package from its own checkout, runs the gate, and exposes `verdict` and `exit-code`.

```yaml
- uses: actions/checkout@v4
- uses: actions/setup-python@v5
  with: { python-version: "3.11" }
- uses: phanindrasai27/trueline@v1
  with:
    folder: notes          # what to index
    state: .trueline       # where the baseline lives, committed
    tolerance: "0.05"      # how much recall may drop before it fails
    fail-on-regression: "true"
```

The baseline is a file, and committing it is what makes the comparison mean anything: `gate` compares the corpus as it is now against the corpus the baseline was built from. The action's body is `scripts/action-gate.sh`, which the workflows run, so the thing in CI is the thing that was tested.

`verdict` is `pass` or `fail`, and it is written even when the step fails, which GitHub needs if you want to comment on a pull request instead of only blocking it. Set `fail-on-regression: "false"` to read the verdict and decide yourself.

## Two jobs, because the dense arms cost a download

The default gate runs every arm the machine can run; on a machine with no embedding backend that is BM25 plus the counting tool, pure Python, deterministic, no model, under a second on a small corpus. That is what runs on every push.

An embedding-model swap is caught by fingerprint even then: `init` records the configured backend and model in the baseline, and `gate` fails when they no longer match, with no model loaded. What that cannot see is the model being silently different under the same name, or dense retrieval degrading for a reason of its own.

For that, `--full` adds the dense and hybrid arms, which needs a model:

```bash
pip install ".[dense]"     # fastembed: onnxruntime, no torch, ~130 MB model
trueline init --folder notes --full    # once, on the model you trust
trueline gate --folder notes --full    # in the second job
```

Measured here: the dense arms take 1.3 s to index 61 notes and about 2 s for 110, and the model load is 0.6 s. With `fastembed` on a cold runner, the install and the model download are the cost, roughly 30 to 60 seconds, which is why it is a separate job on pull requests rather than a step on every push. The workflow in `.github/workflows/retrieval-gate.yml` has both jobs.

## A second corpus shape

`fixtures/quotes` is 24 short notes about films and books: no identifiers, no numbers, no dates in the prose. The question set that comes out of it is lexical and counting only, which is the point: the tool has to work on a shape it was not designed around. `fixtures/quotes-imported` is the same vault after an import added a tag note and a truncated summary note per source note and renamed one. `fixtures/expected.json` records what the gate should say about each, and `tests/test_regress.py` asserts it.

## How the questions are made

No model writes the questions, because a question whose answer a model also wrote is not a test of retrieval. `trueline_gate/qgen.py` derives five families from the corpus by rule:

- **identifier**: a reference number in a note, asked by the noun in front of it
- **lexical**: the note's most distinctive sentence, asked as "what did I write about X"
- **recency**: one subject with two different values in the record; the newest dated note holds the answer, and a note with no date of its own never answers one
- **counting**: how many notes mention X, answered by scanning, never by ranking
- **absent**: something the corpus never mentions

The sealed slice is chosen by hash and never scored by `gate`, so the number you tune against is not the number you report.

## Where it sits among other tools

[docs/positioning.md](docs/positioning.md) is one page on what already exists, checked
against their own docs rather than their launch posts: which of those tools build a
question set without a model, which gate a stored baseline from CI, which name a cause, and
what this one does that they do not. It also says plainly what this will never catch.

## pip install trueline installed something else

That is the other project. `trueline` on PyPI is a dormant spec-driven-development tool for
Claude Code, published since July 2026, and it also ships a `trueline` command. This package
is **`trueline-gate`**, and it is not on PyPI yet, so it is installed from the release wheel
above rather than by name:

```bash
pip uninstall trueline
# then install this package with the command in the install section at the top of this page
trueline --version
```

If `trueline --version` prints a version and `trueline gate --help` lists the gate, you have
the right one. If it offers to initialise a spec directory, you have the other one.

## What this is not

It is not a new retrieval method, and it is not a paper. While building it, four of the ideas it started
from turned out to be already published: a cross-encoder's bias toward older passages, the tax that
reciprocal-rank fusion pays on a corpus with one dominant arm, the difficulty of routing between
retrievers, and temporal drift in a fixed question set. What is left is a harness, an audit of what was
already known, and two negative results worth keeping: collapsing near-identical threads after ranking
does not recover recall, and a percentage threshold does not catch a change that breaks a handful of
questions.

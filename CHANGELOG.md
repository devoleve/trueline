# Changelog

Every number below was measured on the machine described in `docs/benchmarks.md` (1 vCPU,
Xeon 8375C, 2 GB RAM, Python 3.10), on a corpus the repository can rebuild: the demo corpora
from `demo/make_demo.py`, 4,000 and 50,000 documents from `tools/make_wide.py`, or the
fixtures. A figure whose corpus is not one of those does not belong here.

## Unreleased

### A note with no date no longer borrows the file's
Ingest fell back to the file's modification time when a note carried no date of its own, and
the recency family answered those notes' questions from it. That made the digest a fact about
the checkout: a fresh clone writes different mtimes, so identical content digested differently
on two machines, and a gate whose answer depends on when a file was checked out is worse than
a gate with fewer questions. Ingest now records `date: null` for a note with no date, and a
subject stated in such a note is left out of the recency family entirely, because the corpus
cannot establish which of its values is current. `gate` prints how many documents that affects.

Measured on `fixtures/code`, six source files that carry no date: on the shipped code the
same six files digested `c6a442043e27` in one checkout, `e41f72811795` in a second and
`e0628e8d163e` in a third, differing only in their mtimes; on this branch all three digest
`bdd78473cbff`. No question count in this repository moved: demo 51, team-notes 28,
quotes 25, code 11, transcripts 11, pdf 7. `tests/test_undated.py` fails against the old code
and passes against this one.

### The README carried two copies of ten sections
The previous change inserted a second copy of everything from "What it does not do" to the end
of "What a red gate looks like", so the page carried ten headings twice and the acceptance
suite ran seventeen of its commands twice. Both copies also kept figures from before the
question set changed: 25 demo questions where the tool prints 51, 17 questions on
`fixtures/quotes` where it prints 25, and a paired test on 205 dev questions where it runs on
375. The duplicate is deleted, every figure is one the tool prints, and `tests/test_readme.py`
fails if a section appears twice.

### What the gate can catch, at a given question count
New section, with both rows measured on corpora this repository rebuilds. On the 61-note demo
the lexical arm scores 21 dev questions, so one broken question is 4.8% and two fail the 5%
aggregate guard, while one flip is p=0.500 for the paired test. On 4,000 notes it scores 321,
so one question is 0.3% and the aggregate needs seventeen. The paired test needs five one-way
flips whatever the size of the set. Coverage decides what can be seen at all, 27 of 61 notes on
the demo and 400 of 4,000 on the wide corpus, and the protocol cause is the guard that does not
depend on either count.

The same stale figures in `docs/benchmarks.md` and `docs/positioning.md` are corrected: the wide
corpora yield 464 questions (375 dev, 89 sealed, split 79bc6b427171) at both 4,000 and 50,000
documents, and the benchmark's scoring rows are per query now, with the totals given as
arithmetic on that question count.

### A harder question family, and the measurement that says how hard
Word overlap answers most of what this tool asked. Measured with `python -m tools.question_margin`
before this change: on the 61-note demo the gold note was the top document by plain word overlap
for 28 of 28 scored questions, 17 of them by a margin of 0.2 or more; on `fixtures/quotes` 16 of
16, all wide. A question a bag of words already answers cannot tell a good retriever from a bad
one, so the set now carries a sixth family:

- **supersede** asks for the value the newest note contradicts, and names the newest value in the
  question: "What was the retry budget before we changed it to 250 ms?". Overlap points at the
  newest note; only the dates say which value came first. It is the recency family inverted.
- the lexical family gives up half its share to it (0.40 of the limit to 0.30, supersede takes
  0.20), and the default limit is now one and a half questions per document instead of one, so the
  share of notes a question covers does not fall: the demo still covers 29 of 61 notes, a
  200-note corpus 90 of 200.

Measured after, and the honest answer is that it moves one corpus and not the others: on the demo
the gold note is still the top overlap match for 32 of 32 scored questions (100%, unchanged), and
the trivial share falls only from 61% to 59% because the lexical family still fills most of the set.
`examples/team-notes` does move, 16 of 17 top (was 15 of 15) and trivial 71% (was 80%).
`fixtures/quotes` and `fixtures/code` are unchanged at 100%, because those notes carry no values
for supersede to work with.
The demo's known breakage is still caught: corpus-v2 gates exit 1, 2 of 46 dev questions regressed,
near-duplicate dilution, and deleting the note a question came from still exits 1 on `note removed`.

New question counts, measured: demo 55 (46 dev, 9 sealed), `examples/team-notes` 30 (26 dev),
`fixtures/quotes` 21 (17 dev), transcripts 13, code 11, pdf 7; the 4,000-document corpus 364
(291 dev, 73 sealed, split b4dc1b027c97), where `python -m tools.show_gap` still fails the paired
test at p=0.016 with the aggregate passing at 2.0%.

The next release will be 0.2.0, the first on PyPI; see the release workflow.

## 0.2.0

### The gate decides on a paired test, not only a threshold
`gate` runs McNemar's exact test on the questions that changed state (`--alpha`, default
0.05) and keeps the 5% aggregate drop as a second guard. Measured on the wide synthetic
corpus (`python -m tools.show_gap`): six of 205 dev questions break, recall falls 4.0%,
inside the tolerance, so the old percentage-only guard passed it; the paired test fails it
at p=0.016. On the demo and fixture corpora the aggregate is the guard that fires: one flip out of twenty is p=0.500, which the paired test cannot distinguish from noise, so the run fails on the tolerance and passes with a warning when the tolerance is loose enough.

### Question sets scale with the corpus
The families were capped at 8, 8, 6, 8, so no corpus produced more than about 28
questions. The per-family caps are no longer a hard ceiling of 30: they scale with the document
count, up to 1,000 questions. The demo corpus now yields 25 questions rather than 28, because the recency family stopped asking about words the corpus does not use as nouns; the fixture corpus is unchanged at 17
included; the 4,000-document corpus built by `tools.make_wide` yields 264 questions (205 dev, 59 sealed).

### Dense arms are the default when the machine can run them
`gate` gates every arm the machine can run (lexical, dense, hybrid with fastembed
installed) and prints which it chose. `--fast` forces lexical, `--full` forces dense.
Embeddings are cached by content hash in `.trueline/embeddings.json`, so a gate that
re-runs on an unchanged corpus embeds nothing.

### Scale: three fixes, in the order they mattered
- A quadratic set rebuild in `gate` (the set of current document ids was rebuilt inside a
  comprehension over every document) made a 50,000 document gate take minutes. Fixed:
  50,000 documents went from over 100s to 9.4s cold and 5.4s warm; 4,000 from 1.63s to
  1.21s cold and 0.84s warm.
- BM25 scoring was a pure-Python loop over every document for every query term. It now
  uses an inverted index and a numpy accumulation, with the pure path kept for the
  zero-dependency promise and a test that the two agree exactly: 4,000 documents
  5.71 ms/query to 0.14 ms/query (41x), 50,000 documents 103.3 ms/query to 1.70 ms/query
  (61x).
- An incremental manifest of path, size and mtime, so a gate on an unchanged folder reuses
  the last parse instead of re-reading every file.

An IVF approximate index for the dense arms was built, measured and not shipped. The exact
scan is not where the time goes: parsing and the cold embedding pass dominate a warm dense
gate by a wide margin, so the index would have bought a fraction of the total and added
recall risk to the number the tool exists to measure. No figure is quoted, because the
measurement was taken on a corpus that is not in this repository.

### An MCP server, so an agent can gate its own change
Four of the five verbs are MCP tools over stdio (`pip install '.[mcp]'` from a clone, then `trueline-mcp`),
each running the CLI as a subprocess so there is one code path and the MCP answer is the CLI
answer. A test asserts that equality. The worked run in `docs/mcp.md` is
`python -m tools.mcp_demo`: gate fails on the moved corpus, explain names the mechanism and
the fix.

### The verdict as a file
`gate --report` writes the same run as a dark HTML page (one file, no scripts, no external
assets) or a Markdown pull request comment, chosen by extension. The action takes the same
path through a `report:` input, and `docs/ci-report.md` has the workflow that posts the
comment and keeps the page as an artifact.

### Gate your own retriever
`--retriever module:factory` gates any object with `search(query, k)`, with adapters for
LangChain and LlamaIndex that import neither. Swapping the retriever is reported as a change
of instrument and fails, because a drop against a different retriever is not a regression.

### Answer quality, opt-in and separate
`trueline answers` reports, with no model, how many questions were answered rather than
refused, how many cited the note the answer came from, and how many contained the expected
answer verbatim. `--judge` adds a model and refuses to run without `TRUELINE_LLM_URL`. The
gate never calls it.

### The old harness is gone
The tree carried two projects: this four-verb gate and an older multi-arm eval harness.
The harness is removed (fourteen modules, eight tools, two scripts that called a `src`
package that never existed, `requirements.txt` and the devcontainer that pulled torch,
`configs/models.yaml`, the hand-written question set in `evals/`, a write-up describing arms that
no longer exist, and a stale `results/report.html`), and `docs/decisions.md` and `docs/novelty-audit.md` left
before anything else because they measured a private vault and read as notes to self.
What survives is what the gate depends on: the four arms (BM25, dense, hybrid, rerank), the
nine mechanisms in `rules.py`, and the counting-drift rule.

### Corpus and packaging
`tools/make_wide.py` builds a large, easy, synthetic corpus from a stated model with a
fixed seed, and `tools/show_gap.py` reproduces the paired-test measurement on it.
`docs/benchmarks.md` records the machine, the generator command and the per-stage profile.
Version metadata, classifiers, optional extras and project URLs are ready for PyPI.

## 0.1.0

First cut: four verbs (`init`, `run`, `gate`, `explain`; `answers` came later), questions generated by rule with
a sealed split, mechanism diagnosis with a fix per mechanism, a composite action, and two
workflows. The demo corpus and the second corpus shape both gate as documented, and the
pull-request baseline bug is fixed with a test that builds a real repository to prove it.

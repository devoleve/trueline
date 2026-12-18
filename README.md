# verbatim

Retrieval rots silently. Someone imports a folder twice, adds a meeting-notes dump, or re-chunks the index, and search gets worse with no error, no failing test, nothing in the logs.

This is the test that catches it, and it is built around one example.

## The failure it exists for

A corpus of 4,000 notes, 205 dev questions, recall 0.57. Five of the notes the questions
point at get flooded with short notes that repeat their words, the shape an index dump
leaves behind. Seven questions stop working. Recall falls 4.0%.

A 5% threshold passes that change. It is under tolerance, and the average moved by less
than the number someone picked. `python -m tools.show_gap` reproduces it, and the tool
prints both verdicts:

```console
7 of 205 dev questions regressed, 2 causes:
   5  tag list    8 added notes are shorter than half the gold note and carry 2 of the question's terms, ...
   2  unclear     checked 8 added documents above the gold note: ...

aggregate guard (5% tolerance): drop +0.040 -> pass
paired test (alpha 0.05):       p=0.008 -> FAIL
```

The paired test is McNemar's exact test on the questions that changed state: if the change
is noise, each flip is a coin, so seven flips in one direction and none in the other is
not noise. That is the whole thesis. A threshold asks whether the average moved enough. A
test asks whether the change is distinguishable from chance on the same questions, and
names what broke.

The corpus generator behind that example is in the repo (`tools/make_wide.py`), synthetic,
fixed seed, stated model of what a corpus is. The numbers above are from a run, not from a
wish.

## In one command

```console
$ make demo-gate
```

That builds two corpora from scratch, gates the one the baseline was built from, then
gates the one that moved: the first passes, the second exits 1 and names the causes. From
a bare clone with Python 3.10 or newer and nothing else installed. If you would rather not
use make, the same three commands are under [Run it by hand](#run-it-by-hand).

## What it actually does

- `init --folder PATH` reads the folder, derives a question set from the notes by rule with the answers taken verbatim from the notes, seals a slice of it by hash, and stores a baseline in `.verbatim/`. It never writes into the folder it indexes.
- `gate --folder PATH` re-runs those same questions against the corpus as it is now, decides with the paired test and the aggregate guard, names the mechanism behind each question that stopped working, and exits 1. This is the CI surface. It gates every arm the machine can actually run: with a local embedding backend installed (`pip install 'verbatim-gate[dense]'`, keyless, offline after the first download) that is lexical, dense and hybrid; without one it says so and gates lexical only. `--fast` forces lexical, `--full` forces the dense arms.
- `run --folder PATH` shows every retrieval arm the machine can run, one verdict, and a prescription, for when you want to know how the corpus ranks before you gate it.
- `explain ID --folder PATH` takes one failed question apart: baseline rank, rank now, what got above it, the cause, the fix and the basis for the fix.

State lives in `.verbatim/` next to where you run it, never inside the folder being indexed: pointing this at a vault does not write a byte into that vault.

## The numbers, from runs in this repo

Demo corpora, `python demo/make_demo.py`: 61 dated notes, then the same journal six weeks later after an import added 50 documents and deleted one.

| corpus | documents | recall@5 | gate | what it named |
|---|---|---|---|---|
| `demo/corpus-v1`, the baseline | 61 | 1.00 | exit 0 | nothing moved |
| `demo/corpus-v2`, after the bad import | 110 | 1.00 → 0.75 | exit 1 | 3 of 23 dev questions regressed, 2 causes: near-duplicate dilution, term flood. The paired test on those 3 flips gives p=0.125, so the aggregate guard is what fails this one; the paired test is the guard that catches a change too small to move the average |
| `fixtures/quotes` → `fixtures/quotes-imported`, a second corpus shape | 24 → 72 | 1.00 → 0.86 | exit 1 | the tool names no mechanism for this one and says `unclear` instead of guessing |

The same gate on a corpus of seven short notes of my own, where nothing moved: 12 questions (11 dev, 1 sealed), recall@5 1.00, exit 0. Adding two notes kept it at 1.00, so it did not cry wolf on ordinary growth.

Full-arm numbers, on a synthetic 174-note corpus with 24 ground-truth questions, CPU only: dense 0.32, BM25 0.41, hybrid RRF 0.46, hybrid plus cross-encoder rerank 0.19 recall@5. The reranker losing to plain BM25 is the finding the writeup in `docs/` is about, and it is reported as a negative result rather than tuned away.

## Point it at your own notes

Four steps, no key:

```bash
pip install "verbatim-gate[docs]"     # the [docs] extra adds pypdf, for PDF input only
verbatim --state .verbatim init --folder ~/notes
git add .verbatim && git commit -m "retrieval baseline"
verbatim --state .verbatim gate --folder ~/notes     # exits 1 when it regressed
```

It reads Markdown, plain text, HTML, `.docx` and PDF; HTML and docx are parsed with the standard library, PDF needs the extra. The folder can be anything you keep notes or documents in, not just an Obsidian vault.

Two things to know before you trust it on your own corpus:

- Commit `.verbatim/` with the corpus. The comparison only means something if the baseline is stored next to the notes it was built from. In CI the action reads the baseline from the base branch, so a pull request is compared against what is on `main`, not against a baseline the branch just regenerated.
- On a small corpus, dumping every note into the context window is genuinely strong, and the gate will say so: on a seven-note folder, full-context scores 0.71 against BM25's 1.00. The arms separate as the corpus grows past what fits in a prompt, which is the case the tool exists for.

If your corpus is very small or very uniform, `init` may produce few questions (it derives them from the notes, and a folder of near-identical notes yields few distinct ones). That is not a failure, it is the tool telling you there is little to test. The README does not pretend there is a way around it.

## What it does not check

Read this before you rely on it.

- It scores **retrieval**, not answers. The questions are generated by rule, so a passing gate says the right notes still surface, not that a generated answer would be good.
- The default gates **every arm the machine can run**, which is lexical plus dense and hybrid when an embedding backend is installed, and lexical alone with a printed note when it is not. On a machine without one, a regression that only hurts the dense path still passes.
- **The dense arms cost time, not money.** Measured here: the demo corpus (61 notes) gates in 0.63s lexical and 2.06s with the dense arms on a cold cache, 0.97s warm. A 466-note vault gates in 0.60s lexical, 24.9s cold and 0.86s warm. Vectors are cached by content hash in `.verbatim/embeddings.json`, so a gate that re-runs on an unchanged corpus embeds nothing; the first run on a new corpus pays the embedding cost once. The cache is a single JSON file, which is fine at a few thousand notes and is the thing to replace first at ten thousand.
- The decision is a **paired per-question test**: questions that changed state are treated as coin flips under the null (McNemar's exact test, alpha 0.05), so the gate asks whether the change is distinguishable from noise on the same questions. A 5% aggregate drop is kept as a second guard. The question set scales with the corpus: 40 questions up to a hundred documents, then half the document count, capped at a thousand, so a 466-note vault gets 97 questions where it used to get 21. On the demo and fixture corpora the two guards agree, because they are small: three flips out of 23 is p=0.125 and the aggregate is what fires. On the wide synthetic corpus the paired test earns its place, and `python -m tools.show_gap` reproduces it: seven of 205 dev questions break, recall drops 4.0%, which is under the 5% tolerance, and the paired test fails the gate at p=0.008.
- It says nothing about **latency, cost, or memory**.
- Counting questions are answered by **arithmetic** over the corpus, so when the corpus grows the counts move. The gate distinguishes a count that moved because documents were added from one that moved for another reason, and only the second fails the build.
- When it cannot name a mechanism it prints `unclear` rather than inventing one. The second corpus shape above is that case.
- 28 questions on 61 notes is a smoke test, not a benchmark. It is sized to run on every push.
- Sometimes the move is correct. Then you re-baseline on purpose with `init --force`, and the diff of the baseline is the record of what changed.
- Where it sits next to existing tools, and what it will never catch, is in [docs/positioning.md](docs/positioning.md).

## Answer quality, if you want it

Retrieval is what the gate decides. Whether the answer *reads* well is a different
question, and it is a separate verb that the gate never calls:

```bash
verbatim answers --folder notes --limit 40          # no model, no key
verbatim answers --folder notes --judge             # needs VERBATIM_LLM_URL
```

Without a model it reports three numbers from the retrieved context: how many questions it
answered rather than refused, how many cited the note the answer came from, and how many
contained the expected answer verbatim. On the demo corpus, twelve dev questions, arm C:

```console
  answered rather than refused:   4/12
  cited the note the answer came from: 4/12  (0.33)
  answer text present verbatim:   4/12  (0.33)
```

`--judge` adds a model grading each answer against its context, and refuses to run without
`VERBATIM_LLM_URL` set, naming the variable. That refusal is the point: the no-key promise
belongs to the gate, and nothing in `init`, `run`, `gate` or `explain` can reach a model.

## Gate your own retriever

The built-in BM25 is the fast path, not the point. If you already have an index, point the
gate at it and keep the diagnosis:

```bash
verbatim init --folder notes --retriever mypkg.index:make_retriever
verbatim gate --folder notes --retriever mypkg.index:make_retriever
```

`module:factory` is imported and called once; it returns any object with
`search(query, k) -> [(doc_id, score), ...]`. The baseline records which retriever built
it, and a run with a different one says so and fails, because swapping the instrument is
not a regression.

Two adapters are included, and neither adds a dependency: they take an object you already
have and duck-type it.

```python
from verbatim_gate.retrievers import from_langchain, from_llamaindex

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
verbatim gate --folder notes --latency-factor 3     # fail when the median triples
```

The default is advisory because timing on a shared runner is noisy, and a check that flaps
is worse than no check. The tolerance is set from a measured noise floor rather than a
round number: twelve runs of the same corpus on this box gave a coefficient of variation
of 2.3% on the 61-note demo corpus and 3.6% on the 4,000-note one, with a max/min spread
of 1.07x and 1.14x; with four busy cores competing it was 1.11x. A factor of 3 is about
twenty-five times that spread, which is where the recommendation comes from.

## What a red gate looks like

Real output, from the command `make demo-gate` runs:

```console
$ verbatim --state .verbatim-demo gate --folder demo/corpus-v2
verbatim gate  demo/corpus-v2
  baseline 2026-12-18T12:06  61 docs  digest 61b4aec97a42
  now      110 docs  digest c21d92dc7c2e  (+50, -1)

  arm C  bm25           recall@5 1.00 -> 0.75   -0.25   FAIL

  4 counting answer(s) moved because the corpus grew, which is arithmetic, not a regression: 3 to 9 (6 added notes mention it), 4 to 24 (20 added notes mention it), 4 to 24 (20 added notes mention it)
  re-baseline deliberately if the new counts are the ones you want to hold

  3 of 23 dev questions regressed, 2 causes:
     1  near-duplicate dilution    6 documents added since the baseline sit above the gold note and share 58%, 58%, 58% of their words with it
     2  term flood                 6 added notes contain 75%, 75%, 75% of the question's words and answer none of it; the gold note is now at rank 8

  first failure:
    q-lexical-009  What did I write about legal and wants?
    6 documents added since the baseline sit above the gold note and share 58%, 58%, 58% of their words with it
    fix: dedupe on ingest, keeping the newest copy of a near-identical note
    basis: measured (docs/writeup.md, the thread-collapse negative result)

  exit 1: retrieval regressed against the stored baseline. `verbatim explain <id>` for one question.
```

And one question taken apart:

```console
$ verbatim --state .verbatim-demo explain q-lexical-009 --folder demo/corpus-v2
verbatim explain  q-lexical-009
  question  What did I write about legal and wants?
  answer    Log retention is 30 days, and legal wants 90.
  gold      d47be4111b3  'Log retention notes' (2024-02-27)
  baseline  pass  rank 1
  now       rank 7

  cause     near-duplicate dilution
  6 documents added since the baseline sit above the gold note and share 58%, 58%, 58% of their words with it
  fix       dedupe on ingest, keeping the newest copy of a near-identical note
  basis     measured: the ranking-time version of this fix was tried and failed: collapsing near-identical threads after ranking did not recover recall, so the fix has to happen before indexing
  source    docs/writeup.md, the thread-collapse negative result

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
verbatim --state demo/.verbatim init --folder demo/corpus-v1
verbatim --state demo/.verbatim gate --folder demo/corpus-v2   # exits 1
```

`make demo-gate` is those commands plus the passing gate in between, with `--force` so it can be run twice.

## What CI proves

Three workflows run on this repository.

- `retrieval-gate`. The `demo` job installs the package, runs the test suite, gates the demo corpus (must pass), gates the corpus that moved (must exit 1), reads a baseline from the base branch on a pull request (must exit 1 and must name where the baseline came from), and runs the composite action twice, once where the corpus did not move and once where it did. The `dense` job runs on pull requests only because it downloads an embedding model: it asserts the backend is fastembed and that torch is absent, then baselines and gates with `--full`.
- `test`. Two jobs. A matrix runs the test suite and the demo gate on Python 3.10, 3.11, 3.12 and 3.13, which is what caught the supported floor being wrong. The harness builds a synthetic vault, ingests it, runs every arm the runner can, runs the agentic arms against a stub model, and renders the results page.
- `release`. Builds the wheel and the sdist, runs `twine check`, installs the wheel into a clean virtualenv and runs the demo gate from it, then leaves the artifacts. Publishing to PyPI is a separate job behind a tag or a manual dispatch, and it needs a trusted publisher configured on PyPI first, which is why it has not run.

What is proven by a check rather than by inspection: that the gate fails on a corpus that moved (three tests and two workflow steps assert it, and those assertions have failed here for real, which is how two of this repo's defects were found), that a pull request compares against the base branch rather than against itself (`tests/test_pr_baseline.py` builds a real repository and asserts both halves), and that the embedding path really is fastembed on the runner.

Some commits in the history have red runs. They are the commits that were being diagnosed at the time and each is fixed in a later commit; the current heads are green.

## A pull request, not a working copy

On a branch the checkout contains the corpus change. If the branch also carries a regenerated baseline, the gate compares the new corpus against itself and passes, which is the tool failing in its primary use case. So the baseline has to come from the branch the change is going into:

```bash
verbatim gate --folder notes --baseline-ref origin/main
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
| `fixtures/code` (Python, JS, Go, Rust, SQL, shell) | 6 | 12 | 10 / 2 |
| `fixtures/transcripts` (three standups, three speakers each) | 3 | 15 | 12 / 3 |
| `fixtures/pdf` (two printed runbooks) | 2 | 7 | 7 / 0 |
| `fixtures/quotes` (a second shape: short notes, no dates in prose) | 24 | 17 | 11 / 6 |

`python -m tools.make_formats` regenerates the first three from a fixed seed; the numbers
above are what `verbatim init --folder <fixture>` prints. Code files over 400 KB are
reported as too big rather than indexed, because generated and minified files add noise
rather than evidence.

```bash
pip install "verbatim-gate[docs]"     # pypdf, for PDF only
```

When it is missing, the PDFs are skipped with one line naming the install, not a traceback and not silence. Extraction quality is measured rather than assumed, against `pdftotext` as the reference:

| Document | chars (ours / pdftotext) | word F1 | share of reference words recovered |
|---|---|---|---|
| arXiv paper, 12 pages, two columns | 100,450 / 100,719 | 0.980 | 0.986 |
| a generated report, 8 pages | 15,686 / 15,873 | 0.966 | 0.968 |
| a generated plan, 10 pages | 23,900 / 23,777 | 0.967 | 0.960 |

`python tools/measure_extraction.py file.pdf` reproduces it.

## Does it fire when it should?

The demo shows one bad import, which proves the gate can fire. `tools/precision_bench.py` asks the harder question: ten variants of one corpus, five broken and five merely moved, run blind.

| | result |
|---|---|
| degradations caught | 4 of 4 that changed anything (dilution, term flood, deletion, renames) |
| false alarms on clean moves | 0 of 5 (unrelated notes, harmless appends, same topic with new facts, frontmatter edits, renames no question depends on) |
| injected but with no effect | 1 (ten tag notes that did not displace anything at this size, reported rather than scored) |

One rule was changed because of this bench, not because of the demo: a counting answer that moved because the corpus grew is arithmetic, not a regression. It is reported and the gate does not fail on it. Only a count that falls, or rises by more than the added documents explain, fails.

## How far it scales

`tools/scale_bench.py` builds corpora of 1,000 and 10,000 notes and times all three verbs.

| documents | init | gate | run | gate catches a moved corpus |
|---|---|---|---|---|
| 61 | 0.3 s | 0.2 s | 0.2 s | yes |
| 1,000 | 3.2 s | 0.1 s | 0.1 s | yes |
| 10,000 | 4.5 s | 7.0 s | 1.1 s | no, and the reason matters |

Time is not the limit: 7 seconds at ten thousand documents is fine on a free runner. Statistical power is the limit. At 10,000 notes BM25 itself scores 0.29 recall@5 on that corpus, so most questions already fail at the baseline and a regression has nowhere to fall from. The gate prints that warning itself, because a gate with no headroom is a gate that cannot see anything.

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

Each rule prints its basis, so you can weigh it: `measured` comes with the ablation and the number in this repo, `hypothesis` says the fix is plausible and untested, `protocol` says the corpus moved and that is not a retrieval claim. When no rule fires the tool prints `cause unclear` and the checks it ran, because a guessed fix is worse than an honest unknown.

## What the gate runs, and what it leaves out

The gate runs BM25 and the counting tool. Both are pure Python and deterministic, which is what makes them safe to run on every push in about a second.

It does not run the dense, hybrid or rerank arms: they need a local embedding model, a download, and more time than a free runner should spend. That is a real limitation, and it is why the tool measures retrieval shape rather than answering quality. `run --full` covers them on your own machine.

## In CI: the action

`action.yml` is a composite action. It installs the package from its own checkout, runs the gate, and exposes `verdict` and `exit-code`.

```yaml
- uses: actions/checkout@v4
- uses: actions/setup-python@v5
  with: { python-version: "3.11" }
- uses: your-org/verbatim@v1
  with:
    folder: notes          # what to index
    state: .verbatim       # where the baseline lives, committed
    tolerance: "0.05"      # how much recall may drop before it fails
    fail-on-regression: "true"
```

The baseline is a file, and committing it is what makes the comparison mean anything: `gate` compares the corpus as it is now against the corpus the baseline was built from. The action's body is `scripts/action-gate.sh`, which the repo's tests run directly, so the thing in CI is the thing that was tested.

`verdict` is `pass` or `fail`, and it is written even when the step fails, which GitHub needs if you want to comment on a pull request instead of only blocking it. Set `fail-on-regression: "false"` to read the verdict and decide yourself.

## Two jobs, because the dense arms cost a download

The default gate is BM25 plus the counting tool: pure Python, deterministic, no model, 0.2 seconds. That runs on every push.

An embedding-model swap is caught by fingerprint even then: `init` records the configured backend and model in the baseline, and `gate` fails when they no longer match, with no model loaded. What that cannot see is the model being silently different under the same name, or dense retrieval degrading for a reason of its own.

For that, `--full` adds the dense and hybrid arms, which needs a model:

```bash
pip install "verbatim-gate[dense]"     # fastembed: onnxruntime, no torch, ~130 MB model
verbatim init --folder notes --full    # once, on the model you trust
verbatim gate --folder notes --full    # in the second job
```

Measured here: the dense arms take 1.3 s to index 61 notes and about 2 s for 110, and the model load is 0.6 s. With `fastembed` on a cold runner, the install and the model download are the cost, roughly 30 to 60 seconds, which is why it is a separate job on pull requests rather than a step on every push. The workflow in `.github/workflows/retrieval-gate.yml` has both jobs.

## A second corpus shape

`fixtures/quotes` is 24 short notes about films and books: no identifiers, no numbers, no dates in the prose. The question set that comes out of it is lexical and counting only, which is the point: the tool has to work on a shape it was not designed around. `fixtures/quotes-imported` is the same vault after an import added a tag note and a truncated summary note per source note and renamed one. `fixtures/expected.json` records what the gate should say about each, and `tests/test_regress.py` asserts it.

## How the questions are made

No model writes the questions, because a question whose answer a model also wrote is not a test of retrieval. `verbatim_gate/qgen.py` derives five families from the corpus by rule:

- **identifier**: a reference number in a note, asked by the noun in front of it
- **lexical**: the note's most distinctive sentence, asked as "what did I write about X"
- **recency**: one subject with two different values in the record; the newest note holds the answer
- **counting**: how many notes mention X, answered by scanning, never by ranking
- **absent**: something the corpus never mentions

The sealed slice is chosen by hash and never scored by `gate`, so the number you tune against is not the number you report.

## Where it sits among other tools

[docs/positioning.md](docs/positioning.md) is one page on what already exists, checked
against their own docs rather than their launch posts: which of those tools build a
question set without a model, which gate a stored baseline from CI, which name a cause, and
what this one does that they do not. It also says plainly what this will never catch.

## What this is not

It is not a new retrieval method, and it is not a paper. Four of the findings in this project turned out to be already published, and [docs/writeup.md](docs/writeup.md) says which, with citations: the reranker's older-passage bias, the fusion tax, the difficulty of routing between retrievers, and temporal drift in eval sets. What is left is a harness, an audit of what was already known, and two negative results worth keeping. The audit is the useful part for the next person: it saves them the four weeks.

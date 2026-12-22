# Where this stands

One page, written after checking the tools this would sit next to, from their docs rather than their launch posts. The date is December 2026.

## What already exists

The offline, keyless, CI regression gate is not a new idea. Thirteen projects are in the table below. Several are better than this one at parts of it, and two are close enough that the difference is worth naming: `rag-ci` gates a corpus in CI with a paired bootstrap interval, and `rag-eval` separates retrieval from generation.

| Tool | Corpus-derived questions with extracted answers | CI gate against a stored baseline | Names the cause, prescribes a fix | No key, no network |
|---|---|---|---|---|
| Ragas | no: synthesises with an LLM | no stored-baseline gate in the OSS package | no | no |
| promptfoo | no: synthesises from prompts | thresholds per assertion, no baseline diff | no | only with a local provider |
| DeepEval | no: synthesiser writes the answers | pytest-style, comparison in the paid platform | no | no |
| Braintrust | no | experiments, comparison in the app | no | no |
| TruLens | no | no | no | no |
| Arize Phoenix | no | experiment comparison, no exit-code gate | no | local OSS, judge needs a model |
| LangSmith | no | offline eval, compare experiments | no | no |
| rag-ci | partly: ground truth anchored to passages, generation needs an API key | yes, with a paired bootstrap interval | no | gate yes, generation no |
| rag-eval | no, you bring the golden set | yes, exit 1 | separates retrieval from generation | yes |
| rag-eval-harness | no | yes, exit 1 | yes-ish: LLM agents explain the failure | gate yes, explanation no |
| toolkit-rag | no, qrels in | yes, with significance and a GitHub Action | no: which queries, not why | yes |
| onus | no | yes, floor and drop gates | partly: `onus explain` on one item | yes |
| raggate | no | yes | no | yes |
| **trueline** | **yes: by rule, answers taken from the notes, no model** | **yes, exit 1** | **yes: mechanism, basis, fix** | **yes** |

## What this does that those do not

Two things, and neither is a moat:

1. **A prescription with a stated basis.** Every rule prints whether it is `measured` (with the number from a run in this repo), `hypothesis` (plausible, untested), or `protocol` (the corpus moved, which is not a retrieval claim). When no rule fires it prints `cause unclear` and the checks it ran. I could not find a tool that does this: the ones that explain use an LLM to do it, which cannot tell you what the explanation is worth.
2. **A question set built without a model.** Every other generator synthesises questions and answers with an LLM, which needs a key, costs money, and produces a question whose answer the same model wrote. Here the answer is taken verbatim from the note before the question exists, so the whole loop runs offline and the same folder always produces the same questions.

## What it will never catch

- **A dense-only regression on a machine without a backend.** The default gate runs every arm the machine can run, so with fastembed installed the dense arms are gated; without it they are not, and the run says so. What no version catches is a model that is quietly different under the same name, and a dense arm degrading for its own reasons on a machine that cannot run it.
- **Answer quality.** No model runs, so nothing here judges whether an answer reads well. It judges whether the note that answers a question still reaches the top of the list, and whether a count is still a count.
- **A corpus that is wrong.** If the note itself is wrong, the gate is happy. It tests retrieval against the record, not the record against the world.
- **Scale.** 55 questions on 61 notes is a smoke test sized to run on every push. It is not a benchmark, and a one-question move on 26 dev questions is noise. At 10,000 documents the gate runs in 1.5 s cold and 1.3 s warm, but BM25 itself only scores 0.26 recall@5 there, so a regression has nowhere to fall from and the gate says so.
- **False alarms.** Measured rather than asserted since this page was written: 240 benign edits and 40 controls over 40 corpora, and no corpus produced a false alarm (0 of 40, 95% upper bound 8.8%). The same runs price the blind spot: a change that breaks one to four of 291 questions passes, and the aggregate guard alone would miss every regression under a 5% drop (`docs/precision.md`, `python -m tools.precision`). The corpus is synthetic and its weaknesses are stated there, so the figure bounds that bench rather than every vault.

## Who should use it

Someone with a folder of notes or documents and a search box over it, who has already been surprised by a bad answer after an import. Not a team with a hosted eval platform and a golden set: they have this covered.

## What changed since this was written

Two things moved after the table above was put together, and both are measured in this
repo rather than asserted:

- **The decision is a paired test, not only a threshold.** `gate` runs McNemar's exact test
  on the questions that changed state and keeps the 5% aggregate drop as a second guard.
  On the wide synthetic corpus a change that breaks six of 291 dev questions, recall
  down 2.0%, passes the percentage guard and fails the paired test at p=0.016
  (`python -m tools.show_gap`). Among the tools in the table, the ones that gate on a
  stored baseline use a floor or a drop threshold; the ones with statistics use them to
  compare experiments rather than to decide a build.
- **Scale is measured, not claimed.** A quadratic set rebuild made a 50,000 document gate
  take minutes; with that fixed, an inverted index plus numpy scoring, and an incremental
  manifest, the same gate is 9.4s cold and 5.4s warm on one vCPU (`docs/benchmarks.md`).
  An approximate vector index was built, measured and deliberately not shipped: the exact
  scan is not where the time goes. No figure is quoted here, because the measurement was
  taken on a corpus that is not in this repository.

The honest gap that remains: everything here is about **retrieval**, and none of it looks
at whether an answer reads well. The tools in the table are mostly about that second
question. They are complements, not substitutes, and this repo says so in its own limits
section rather than implying otherwise.


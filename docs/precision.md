# What the gate costs: false alarms, and how small a regression it can see

`docs/positioning.md` listed false alarms as the honest gap: the repo had no precision bench,
so it had no precision figure. This is the bench, and these are the two numbers it prints.

The question, in one sentence: **when the gate exits 1, was there a regression; and how many
questions have to break before it says so?**

The answer, from 480 runs over 40 independently generated corpora:

- **0 of 280 benign edits failed the gate.** Seven classes of edit that no one would call a
  regression, forty corpora each. Wilson 95% upper bound 1.4% on the pooled rate.
- **A change that breaks one to four of 291 questions passes every time.** 0 of 100 such runs
  failed. At five broken questions it fails 40 of 40. The transition is exactly where the
  README's arithmetic puts it.

**Machine:** 1 vCPU (AMD EPYC 9755), 2 GB RAM, Python 3.10.12, no embedding backend installed,
so every run here is the lexical arm. A different machine changes the wall time and nothing
else: the corpus, the questions and the verdicts are deterministic given a seed.

**Corpora:** `tools/make_wide` at 4,000 notes, seeds 1000-1039, one corpus per seed. Each has
364 questions, 291 of them dev, and its own baseline; recall@5 at the baseline ranges 0.50 to
0.56 across seeds, so every comparison below is against the corpus's own baseline rather than
against a fixed number. The generator is the one the README's figures come from: 250 subjects
with two-word names, four dated notes each, no duplicates.

## What a benign edit is here

Seven classes, each applied to a whole corpus and then reverted, so every class is measured
against the same baseline:

| class | what changed | what it models |
|---|---|---|
| `unchanged` | nothing | the gate's own determinism |
| `rename` | every note renamed, bytes identical | retitling notes, moving a dated prefix |
| `frontmatter` | a `tags:` line added, body identical | tagging notes |
| `rewrap` | body re-wrapped at 60 columns | a formatter or an editor |
| `append` | one sentence appended to every note | annotating notes without changing a figure |
| `expand` | two sentences of unrelated prose appended | adding context to notes |
| `new-notes` | 400 notes added, 10% of the corpus | a week of notes on new projects |

The first three cannot move a ranking at all: the indexed text is the body, and it does not
change. They are in the bench because a failure there would be a defect in the gate rather
than a regression, and because `rename` exercises the path that follows content across a path
change. The last four do change the text of the corpus.

## Precision: 480 runs, 280 benign edits, no false alarm

```console
$ python -m tools.precision --replicates 40
```

| condition | runs | failed | rate | 95% interval | broke (mean) |
|---|---|---|---|---|---|
| `unchanged` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |
| `rename` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |
| `frontmatter` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |
| `rewrap` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |
| `append` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |
| `expand` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |
| `new-notes` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |

Pooled: 0 of 280, 95% upper bound 1.4%. Per class the bound is 8.8%, which is what 40 runs can
say about a zero.

`new-notes` is the interesting row, and its `broke` of 0.0 is not the whole story: it moves 2.4
questions per run on average. Every one of those is a counting question whose answer rose
because 400 notes now mention the thing being counted. The gate explains those as arithmetic
and does not count them as regressions, which is the behaviour `explained_drift` exists for.
No retrieval question moved: a 10% import of notes on new subjects displaced no gold note on
any of the 40 corpora.

The `rename` runs also printed the rename note every time, so the path that follows content
across a path change was exercised rather than skipped.

## Detection: the transition sits at five broken questions

The regression is the mechanism `tools/show_gap` uses: a gold note flooded with eight short
notes that repeat its own words. One gold note carries more than one question, so the number
of notes flooded is not the number of questions broken; the table is binned by what the gate
counted as broken, read from the run.

| questions the gate counted as broken | runs | gate failed | rate | 95% interval | median recall drop |
|---|---|---|---|---|---|
| 1-4 | 100 | 0 | 0% | 0.0%-3.7% | 0.008 |
| 5-9 | 40 | 40 | 100% | 91.2%-100% | 0.025 |
| 10-19 | 44 | 44 | 100% | 92.0%-100% | 0.071 |
| 20-39 | 16 | 16 | 100% | 80.6%-100% | 0.083 |

The same runs, scored by each guard on its own, which is what this would be with only one of
them:

| questions broken | runs | paired test alone | aggregate guard alone |
|---|---|---|---|
| 1-4 | 100 | 0 | 0 |
| 5-9 | 40 | 40 | **0** |
| 10-19 | 44 | 44 | **24** |
| 20-39 | 16 | 16 | 16 |

The paired test needs five one-way flips before it can fail anything (p=0.031), and that is
where the measured step is: nothing below five, everything at five and above. The aggregate
guard, which is the percentage threshold the README argues against, would have passed every
one of the 40 regressions in the 5-9 band and 20 of the 44 in the 10-19 band. Below a 5% drop,
the paired test is the whole gate.

At the boundary the two overlap. Flooding four gold notes broke 4.7 questions on average and
failed 20 of 40 runs: the mean straddles five, and which side a run lands on is a property of
how many questions that corpus happened to generate per note, not of the gate.

## What the blind spot costs, and what it would cost to close it

A change that breaks one to four of 291 dev questions moves recall@5 by 0.3% to 1.4% and
passes. On this population it also never fired wrongly, and no benign edit moved a single
retrieval question: the two facts are the same measurement, and they say something the repo
did not have before.

It says the tolerance is not currently paying for false alarms on this bench. A rule that
failed on any named cause, or on two one-way flips, would have caught 100 of the 100 runs in
the 1-4 band and cost nothing here. It would also change what the tool is: `docs/positioning.md`
and the README both argue that one flip is what noise looks like, and the corpus this bench
generates cannot produce the case where that argument bites, because its subjects are
identified by two rare words and a benign edit cannot displace one. A real vault with
overlapping vocabulary can. So the bench prices the blind spot and does not recommend a fix;
the case the tolerance exists for is not in it.

## What this does not measure

- **The dense arms.** No embedding backend was installed on the bench machine, so every run
  here is the lexical arm. A dense or hybrid arm's precision is unmeasured, and the gate's
  default gates those arms when a backend is present.
- **One regression mechanism.** Term flood, from `tools/show_gap`. A regression that removes a
  note, changes a tokenizer or reshuffles ties is not in this bench; the first is a protocol
  failure rather than a statistical one, and the gate already fails it regardless of p.
- **A real vault.** The corpus is synthetic and states its model. The number bounds this bench:
  40 corpora are enough to put a 1.4% ceiling on a zero, not enough to measure a rate below it.
- **Whether a broken question is a bad answer.** Same limit as everywhere else in this repo:
  this is retrieval, not answer quality.

## Reproducing

```console
$ python -m tools.precision --replicates 40 --json results/precision-2026-12-23.json
$ python -m tools.precision --from-json results/precision-2026-12-23.json
```

The second command reprints both tables from the committed records without re-running
anything. The first takes about six minutes on one vCPU; the committed file was produced in
five blocks of eight replicates, each writing the same file with `--append`, which merges the
records by seed so the file is what one run would have written:

```console
$ for base in 1000 1008 1016 1024 1032; do
    python -m tools.precision --replicates 8 --docs 4000 --seed-base $base \
        --json results/precision-2026-12-23.json --append
  done
```

`--seed-base` changes the corpora and nothing else. Both paths print the same tables, and the
raw file carries one record per run: seed, the questions broken and recovered, the recall drop,
the p-value, and which guard fired.

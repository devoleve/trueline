# What the gate costs: false alarms, and how small a regression it can see

`docs/positioning.md` listed false alarms as the honest gap: the repo had no precision bench,
so it had no precision figure. This is the bench, and these are the two numbers it prints.

The question, in one sentence: **when the gate exits 1, was there a regression; and how many
questions have to break before it says so?**

The answer, from 480 runs over 40 independently generated corpora:

- **No benign edit failed the gate.** 240 edits over six classes, forty corpora each, and 40
  untouched controls alongside them: 0 failures in 280 runs. The unit of this measurement is
  the corpus, not the run, because the seven conditions are applied to the same corpus in turn;
  at corpus level the rate is 0 of 40, a 95% upper bound of 8.8%.
- **A change that breaks one to four questions passes.** 0 of 100 such runs failed, and at five
  broken questions it fails 40 of 40. The step is where the paired test's arithmetic puts it:
  five one-way flips give p=0.031 one-sided, and nothing below five can reach alpha 0.05.

**Machine:** 1 vCPU (AMD EPYC 9755), 2 GB RAM, Python 3.10.12, no embedding backend installed,
so every run here is the lexical arm. The machine moves the wall time and nothing else: the
corpus, the questions and the verdicts are deterministic given a seed.

**Corpora:** `tools/make_wide` at 4,000 notes, seeds 1000-1039, one corpus per seed. Each has
364 questions, 291 of them dev, and its own baseline. Baseline recall@5 runs from 0.496 to
0.624 across the 40 corpora, median 0.558, so every comparison below is against the corpus's own
baseline rather than against a fixed number.

## What these corpora are, including where they are weak

The generator builds `notes // 4` subjects, 1,000 of them for a 4,000-note corpus, and draws
each subject's name from 24 adjectives by 24 nouns, 576 pairs. So names repeat: on seed 1000
there are 472 distinct names and one is shared by 28 notes. A question about a name is a
question about every note that carries it, and when more notes carry the name than there are
places in the top five, no ranking can decide it.

That is measurable, and it is most of the baseline:

| notes sharing the gold note's name | scored lexical questions | pass at the baseline |
|---|---|---|
| 2-4 | 39 | 100% |
| 5-9 | 69 | 59% |
| 10 or more | 134 | 31% |

242 scored lexical questions on seed 1000. So the baseline recall of about 0.50 is mostly
ambiguous questions rather than hard ones, which is what `docs/ceiling.md` says about the large
corpora in general. Two consequences for the numbers below, both stated rather than buried:

- The precision figure is **empirical, not structural**. A benign edit could displace a gold
  note, and among the 39 questions in the 2-4 band it would show up as a break. On these 280
  runs none did; that is a measurement, and the corpus does not guarantee it.
- The 39 questions in the 2-4 band are the part of the set where a break is unambiguous, rather
  than a coin flip among ties, which is what lets the detection curve below be read as detection
  rather than tie noise.

## What a benign edit is here

Six classes, each applied to a whole corpus and then reverted, so every class is measured
against the same baseline, plus an untouched control:

| class | what changed | what it models |
|---|---|---|
| `unchanged` | nothing | control: the gate's own determinism |
| `rename` | every note renamed, bytes identical | retitling notes, moving a dated prefix |
| `frontmatter` | a `tags:` line added, body identical | tagging notes |
| `rewrap` | body re-wrapped at 60 columns | a formatter or an editor |
| `append` | one sentence appended to every note | annotating notes without changing a figure |
| `expand` | two sentences of unrelated prose appended | adding context to notes |
| `new-notes` | 400 notes added, 10% of the corpus | a week of notes on new projects |

The first three leave every indexed word where it was: the body is what is indexed, and in
`rename` and `frontmatter` it does not change at all. `rewrap` changes the whitespace and not
the words. They are in the bench because a failure there would be a defect in the gate rather
than a regression, and because `rename` exercises the path that follows content across a path
change. The last three do change the text of the corpus.

## Precision: 280 runs, 240 benign edits, no false alarm

```console
$ python -m tools.precision --replicates 40
```

| condition | runs | failed | rate | 95% interval | broke (mean) |
|---|---|---|---|---|---|
| `unchanged` (control) | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |
| `rename` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |
| `frontmatter` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |
| `rewrap` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |
| `append` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |
| `expand` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |
| `new-notes` | 40 | 0 | 0% | 0.0%-8.8% | 0.0 |

The per-row interval is 8.8% because that is what 40 independent units can say about a zero,
and for the precision claim those units are the 40 corpora, not the 280 runs: the seven
conditions share a corpus, so their outcomes are not independent and a pooled interval over
280 runs would be about six times too narrow. The honest statement is **0 of 40 corpora
produced a false alarm, 95% upper bound 8.8%**, over 240 benign edits.

`new-notes` is the row with something inside it: it moves 2.4 questions per run on average.
Every one of those is a counting question whose answer rose because 400 notes now mention the
thing being counted. The gate explains those as arithmetic and does not count them as
regressions, which is what `explained_drift` exists for. No retrieval question moved: a 10%
import of notes on new subjects displaced no gold note on any of the 40 corpora, including the
39 questions on seed 1000 whose name is shared by only a handful of notes.

The `rename` runs also printed the rename note every time, so the path that follows content
across a path change was exercised rather than skipped.

## Detection: the transition sits at five broken questions

The regression is the mechanism `tools/show_gap` uses: a gold note flooded with eight short
notes that repeat its own words. One gold note carries more than one question, so the number of
notes flooded is not the number of questions broken; the table is binned by what the gate
counted as broken, read from the run.

| questions the gate counted as broken | runs | gate failed | rate | 95% interval | recall drop, range |
|---|---|---|---|---|---|
| 1-4 | 100 | 0 | 0% | 0.0%-3.7% | 0.4% to 1.7% |
| 5-9 | 40 | 40 | 100% | 91.2%-100% | 2.0% to 3.8% |
| 10-19 | 44 | 44 | 100% | 92.0%-100% | - |
| 20-39 | 16 | 16 | 100% | 80.6%-100% | - |

The same runs, scored by each guard on its own, which is what this would be with only one of
them:

| questions broken | runs | paired test alone | aggregate guard alone |
|---|---|---|---|
| 1-4 | 100 | 0 | 0 |
| 5-9 | 40 | 40 | **0** |
| 10-19 | 44 | 44 | **24** |
| 20-39 | 16 | 16 | 16 |

The paired test is one-sided, and one-sided is the choice that puts the step at five: five
one-way flips give p=0.031, six give 0.016, and a two-sided test would need six. The aggregate
guard, the percentage threshold the README argues against, would have passed every one of the
40 regressions in the 5-9 band and 20 of the 44 in the 10-19 band. Below a 5% drop the paired
test is the whole gate.

At the boundary the two overlap. Flooding four gold notes broke 4.7 questions on average and
failed 20 of 40 runs: the mean straddles five, and which side a run lands on is a property of
how many questions that corpus happened to generate per note, not of the gate.

## What the blind spot costs, and what closing it would cost

A change that breaks one to four questions moves recall@5 by 0.4% to 1.7% and passes. On this
population nothing benign was ever mistaken for that: no edit moved a single retrieval
question, so a rule that failed on two one-way flips, or on any broken question with a named
cause, would have caught 100 of the 100 runs in the 1-4 band and cost nothing here.

That is a fact about this bench and not yet an argument for the change. The bench's questions
are frequently ambiguous by construction (134 of 242 on seed 1000 sit in a tie wider than five),
and a real vault with overlapping vocabulary is where a single flip can be a real displacement
or a coin landing the other way. So this page prices the blind spot and leaves the rule alone:
the case the tolerance exists for is not in this corpus, and inventing it here would be
tuning the bench to the answer.

## What this does not measure

- **The dense arms.** No embedding backend was installed on the bench machine, so every run
  here is the lexical arm. A dense or hybrid arm's precision is unmeasured, and the gate's
  default gates those arms when a backend is present.
- **One regression mechanism.** Term flood, from `tools/show_gap`. A regression that removes a
  note, changes a tokenizer or reshuffles ties is not in this bench; the first is a protocol
  failure rather than a statistical one, and the gate already fails it regardless of p.
- **A real vault.** The corpus is synthetic and its weakness is stated above. Forty corpora put
  an 8.8% ceiling on a zero at corpus level; they do not measure a rate below that.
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

The file records both: `command` is the one-go command that reproduces the population, and
`blocks` lists the five commands that actually produced it. Every record carries the seed, the
baseline and post-gate recall, the questions broken and recovered, the recall drop, the
p-value, and which guard fired, so the baseline recall quoted above is checkable from the file
without rebuilding a corpus.

# A real corpus, and what the tool says about it

`team-notes/` is twelve hand-written notes from a small engineering team: a deploy
checklist, a postmortem, a pricing decision, a retry policy, a hiring plan, and so on. No
synthetic generation, no special formatting, no dates in the prose that the tool needs.
Regenerate it with `python -m tools.make_example`.

```console
$ trueline init --folder examples/team-notes
trueline init  examples/team-notes
  12 documents, 28 questions (24 dev, 4 sealed, split 98cc754e015d)
  arm C  recall@5 1.00   13/13 pass
  baseline stored in /tmp/ex-new/baseline.json, digest 34aad2e33f01

  next: commit the baseline, then run `trueline gate` in CI

$ trueline gate --folder examples/team-notes
trueline gate  examples/team-notes
  baseline 2026-12-19T00:24  12 docs  digest 34aad2e33f01
  now      12 docs  digest 34aad2e33f01  (+0, -0)

  arm C  bm25           recall@5 1.00 -> 1.00   +0.00   ok
  latency  median 0.03 ms -> 0.03 ms  1.00x  (reported only)

  paired  arm C  no question changed state
  note: the baseline was built from this exact corpus, so nothing has moved. On a pull request pass --baseline-ref <base branch>.
  no dense baseline stored: run `trueline init --full` once on the model you trust, then gate --full compares against it

  no regression: every dev question that passed still passes
```

The baseline is not perfect, and that is worth saying: the corpus cannot answer every
question the generator derives from it, and a gate against a perfect baseline could only
ever catch a fall from perfect.

## Unchanged: it passes, and says why

```console
$ trueline gate --folder examples/team-notes
trueline gate  examples/team-notes
  baseline 2026-12-18T15:44  12 docs  digest 34aad2e33f01
  now      12 docs  digest 34aad2e33f01  (+0, -0)

  arm C  bm25           recall@5 1.00 -> 1.00   +0.00   ok
  latency  median 0.06 ms -> 0.06 ms  1.00x  (reported only)

  paired  arm C  no question changed state
  note: the baseline was built from this exact corpus, so nothing has moved. On a pull request pass --baseline-ref <base branch>.

  no regression: every dev question that passed still passes
```

## What this pair is for

Two runs on the same twelve notes, one where nothing moved and one where the corpus was
copied. The tool reports what happened rather than what was expected, including when the
answer is "this change helped": a duplicated note makes the answer text appear twice, and
recall goes up. On a corpus with more competing notes the same duplication dilutes instead,
which is the failure `python -m tools.show_gap` demonstrates at 4,000 documents.

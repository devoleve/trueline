# Benchmarks: where a gate actually spends its time

The question this answers: is the language the bottleneck, or the algorithm? Measured
rather than argued, on one machine, with the corpus generator in this repo so anyone can
repeat it.

**Machine:** 1 vCPU, Intel Xeon Platinum 8375C at 2.90 GHz, 2 GB RAM, Python 3.10.12,
numpy 2.x present (it is an optional accelerator, not a dependency). A single small VM, so
absolute numbers will be slower than a laptop and much slower than a runner with four
cores. The ratios are the point.

**Corpora:**

```bash
python -m tools.make_wide --notes 4000  --out /tmp/wide/notes
python -m tools.make_wide --notes 50000 --out /tmp/wide50/notes
trueline --state /tmp/wide/state init --folder /tmp/wide/notes      # 464 questions, 375 dev
```

Both are the same generator at two sizes. Measured, not assumed: `trueline init` on each
prints the same 464 questions (375 dev, 89 sealed) with the same split digest
79bc6b427171, because the generator draws from a fixed seed and the family caps bind at
both sizes rather than the document count.

## Wall time by stage

`trueline gate --fast` on an unchanged corpus, so no embeddings are involved and the
numbers are the lexical path: read and parse the notes, build the index, then score the
dev questions.

| stage | 4,000 documents | 50,000 documents |
|---|---|---|
| read + parse (ingest, frontmatter, dates) | 0.28 s | 3.6 s |
| BM25 index build | 0.07 s | 0.9 s |
| scoring, pure Python | 5.7 ms/query | **103 ms/query** |
| scoring, inverted index + numpy | 0.14 ms/query | 1.7 ms/query |

The scoring rows are per query, because a total is just the question count times those
figures and the question count is a property of the corpus rather than of the scorer. At
the 375 dev questions the two corpora produce, a pure-Python scoring pass is 2.1 s at
4,000 documents and 39 s at 50,000, against 0.05 s and 0.6 s on the inverted index.

At 50,000 documents the scoring loop is 39 of the ~44 seconds, so it is the dominant
stage, and it is dominant because it is a pure-Python loop over every document for every
query term. That is a language-shaped cost in the sense that matters: it disappears when
the loop does.

## What numpy alone recovers

The hot loop is `BM25.scores`: for every document, for every query term, a dict lookup and
an arithmetic term. Two changes, both in `trueline_gate/bm25.py`:

1. An inverted index, built once, so a query touches only the documents that contain its
   terms instead of all of them.
2. The per-term accumulation vectorised over those postings with numpy, with the same
   tie-break as the pure path (document order) so the two paths cannot disagree.

| corpus | pure Python | numpy | speedup |
|---|---|---|---|
| 4,000 documents | 5.71 ms/query | 0.14 ms/query | 41x |
| 50,000 documents | 103.3 ms/query | 1.70 ms/query | 61x |

Correctness: on 60 lexical queries the two paths return the same top-5 ids in the same
order with a largest score difference of 0.000000, and on 200 random queries over the
110-document demo corpus the same holds with 0 mismatches. `tests/test_regress.py` asserts
the equality on a four-document corpus, which is the version that runs on every push.

The index build costs more with postings (0.9 s to 1.8 s at 50,000 documents, once per
run) and buys back 20 seconds of query time. Without numpy the tool falls back to the pure
loop, which is the zero-dependency promise and is what the fallback path is for.

## What is left after that

With the scoring loop fixed, at 50,000 documents the time is roughly 3.6 s parsing, 1.8 s
building the index, and 0.6 s scoring. Parsing is now the largest single stage: reading
50,000 small files, matching frontmatter, deriving dates, and building the document
records. That is I/O plus regex plus object construction, all improvable in Python (batch
the reads, skip the dataclass round-trip, avoid `asdict` on every document, which the
profile shows at 2.7 s of the 8 s ingest under `cProfile`).

The dense arms are a different shape of cost and are not in the table above. Embedding a
large corpus once is the expensive part, which is why vectors are cached by content hash in
`.trueline/embeddings.json` and why the gate on an unchanged corpus embeds nothing. This
note carries no dense timing, because the only dense timings measured so far were taken on a
corpus that is not in this repository and cannot be rebuilt from it.

## Answer

At 50,000 documents the dominant stage is the pure-Python scoring loop, and numpy over an
inverted index removes 61x of it in a few lines. Nothing here suggests a rewrite in a
faster language would be the better use of the time: after this change the largest
remaining stage is file parsing, which is also fixable in Python, and the dense path is
dominated by embedding work that a compiled language would not make disappear. If this
ever needs to go faster, the order is: parse fewer times, cache more, add an approximate
nearest-neighbour index, and only then ask what language the inner loop is written in.

## Reproducing

```bash
python -m tools.make_wide --notes 50000 --out /tmp/wide50/notes
trueline --state /tmp/wide50/state init --folder /tmp/wide50/notes
time trueline --state /tmp/wide50/state gate --folder /tmp/wide50/notes --fast
```

The per-stage numbers above come from `cProfile` over ingest, index build and query
scoring, not from timers added by hand. The two-path comparison is the same corpus with
`trueline_gate.bm25._np` set to `None`.

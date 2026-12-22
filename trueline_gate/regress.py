"""The verbs: init, run, gate, explain, answers.

The claim this tool makes is narrow and testable: retrieval rots silently when a
corpus moves, and a stored baseline plus a named cause catches it before a user
does. Everything here is offline, dependency-free and deterministic.

State lives in .trueline/ next to where you run it, never inside the folder being
indexed: pointing this at a vault must not write a byte into that vault.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import math
import re
import shutil
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

from . import dense, qgen, rules
from .counting import answer as count_answer, mentions
from .ingest import ingest
from .retrieval import Corpus, search
from .bm25 import K1 as BM25_K1, B as BM25_B

STATE = Path(".trueline")
FAST_ARMS = (("C", "bm25"),)
SLOW_ARMS = (("B", "dense"), ("D", "hybrid rrf"), ("E", "rerank"))
K = 5
TOLERANCE = 0.05
ALPHA = 0.05
WORD = re.compile(r"[a-z0-9][a-z0-9'_-]{2,}")


# ---------------------------------------------------------------- corpus state

def _manifest(folder: Path) -> dict[str, list[int]]:
    """path -> [size, mtime_ns] for every readable file under the folder.

    This is what makes an incremental gate possible: if the manifest is identical to the
    one stored with the last snapshot, nothing has to be read or parsed again.
    """
    out: dict[str, list[int]] = {}
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            try:
                st = p.stat()
            except OSError:
                continue
            out[str(p.relative_to(folder))] = [st.st_size, st.st_mtime_ns]
    return out


def snapshot(folder: str | Path, state: Path = STATE, exclude=()) -> dict:
    """Ingest the folder into state/corpus and return the documents plus a digest.

    If the folder is byte-for-byte the same as the last snapshot (same paths, sizes and
    mtimes), the previous parse is reused instead of reading every file again. That is the
    difference between a gate that scales and one that re-parses a 50,000-file corpus on
    every push.
    """
    folder = Path(folder).expanduser().resolve()
    if not folder.is_dir():
        raise SystemExit(f"not a folder: {folder}")
    out = state / "corpus"
    files = _manifest(folder)
    patterns = sorted(set(exclude))
    cached_manifest = state / "manifest.json"
    if (out / "documents.jsonl").exists() and cached_manifest.exists():
        try:
            cache = json.loads(cached_manifest.read_text(encoding="utf-8"))
            if (cache.get("path_format") == "posix" and cache.get("files") == files
                    and cache.get("exclude") == patterns):
                unmatched = cache.get("unmatched_excludes", [])
                for pattern in unmatched:
                    print(f"warning: --exclude {pattern!r} matched no files", file=sys.stderr)
                raw = (out / "documents.jsonl").read_bytes()
                docs = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
                return {"docs": docs, "dir": out, "digest": hashlib.sha256(raw).hexdigest()[:12],
                        "summary": {"documents": len(docs), "reused": True,
                                    "unmatched_excludes": unmatched}, "folder": str(folder),
                        "reused": True}
        except Exception:
            pass
    if out.exists():
        shutil.rmtree(out)
    cached_manifest.unlink(missing_ok=True)
    summary = ingest(folder, out, "L3", exclude=exclude)
    try:
        state.mkdir(parents=True, exist_ok=True)
        cache = {"path_format": "posix", "files": files, "exclude": patterns,
                 "unmatched_excludes": summary["unmatched_excludes"]}
        cached_manifest.write_text(json.dumps(cache), encoding="utf-8")
    except Exception:
        pass
    raw = (out / "documents.jsonl").read_bytes()
    docs = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    return {"docs": docs, "dir": out, "digest": hashlib.sha256(raw).hexdigest()[:12],
            "summary": summary, "folder": str(folder)}


def _words(text: str) -> set[str]:
    return {w for w in WORD.findall(text.lower())}


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


# -------------------------------------------------------------------- scoring

def score(corpus: Corpus, questions: list[dict], arm: str, k: int = K, index=None,
          retriever=None) -> dict:
    per, rows, counts = {}, [], []
    for q in questions:
        fam = q["family"]
        if fam == "absent":
            per[q["id"]] = {"pass": None, "note": "not gated: no model runs here"}
            continue
        if fam == "counting":
            got, how = count_answer(corpus, q["question"])
            ok = got is not None and got == q["answer"].strip()
            per[q["id"]] = {"pass": ok, "got": got, "expected": q["answer"], "how": how}
            counts.append(ok)
            continue
        started = time.perf_counter()
        if arm == "C" and retriever is not None:
            ranked = [d for d, _ in retriever.search(q["question"], k)]
        elif arm == "B" and index is not None:
            ranked = [d for d, _ in index.search(q["question"], k)]
        elif arm == "D" and index is not None:
            lexical = [d for d, _ in corpus.bm25.search(q["question"], 50)]
            vecs = [d for d, _ in index.search(q["question"], 50)]
            ranked = [d for d, _ in dense.rrf([lexical, vecs])][:k]
        else:
            ranked = [d for d, _ in search(corpus, arm, q["question"], k=k)]
        gold = set(q["sources"])
        rank = next((i for i, d in enumerate(ranked, 1) if d in gold), None)
        hit = any(q["answer"].lower() in corpus.by_id[d].text.lower()
                  for d in ranked if d in corpus.by_id)
        per[q["id"]] = {"pass": bool(rank), "rank": rank, "answer_in_topk": hit, "top": ranked,
                        "ms": round((time.perf_counter() - started) * 1000, 3)}
        rows.append(bool(rank))
    n = len(rows) or 1
    times = [v["ms"] for v in per.values() if "ms" in v]
    return {"per": per, "n": len(rows), "passed": sum(1 for r in rows if r),
            "median_ms": round(statistics.median(times), 3) if times else None,
            "counting": {"n": len(counts), "passed": sum(1 for c in counts if c)},
            "recall@k": round(sum(1 for r in rows if r) / n, 3),
            "answer_in_topk": round(sum(1 for qid, v in per.items() if v.get("answer_in_topk")) /
                                    max(1, len([v for v in per.values() if "answer_in_topk" in v])), 3)}


def arms_available() -> list[tuple[str, str]]:
    """The dense arms run when the embedding backend this package ships is importable."""
    return list(FAST_ARMS) + list(SLOW_ARMS) if dense.available() else list(FAST_ARMS)


# ------------------------------------------------------------------ questions

def load_questions(state: Path = STATE) -> list[dict]:
    path = state / "questions.jsonl"
    if not path.exists():
        raise SystemExit("no baseline here: run `trueline init --folder PATH` first")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _repo_root() -> Path:
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit("--baseline-ref needs a git repository: run this inside the checkout")
    return Path(r.stdout.strip())


def load_from_ref(ref: str, state: Path = STATE) -> tuple[list[dict], dict]:
    """Read the baseline and the question set as they are on another ref.

    This is the whole point of a pull-request gate. The branch under review contains
    the corpus change, and if it also contains a regenerated baseline, comparing the
    branch against itself passes every time. The baseline has to come from the branch
    the change is going into.
    """
    root = _repo_root()
    try:
        rel = Path(state).resolve().relative_to(root)
    except ValueError:
        raise SystemExit(f"--state must live inside the repository to read it from {ref}")

    def show(name: str) -> str:
        r = subprocess.run(["git", "show", f"{ref}:{(rel / name).as_posix()}"], capture_output=True, text=True)
        if r.returncode != 0:
            detail = (r.stderr.strip().splitlines() or ["not found"])[-1]
            raise SystemExit(f"cannot read {rel / name} at {ref}: {detail}")
        return r.stdout

    baseline = json.loads(show("baseline.json"))
    questions = [json.loads(line) for line in show("questions.jsonl").splitlines() if line.strip()]
    return questions, baseline


def load_baseline(state: Path = STATE) -> dict:
    path = state / "baseline.json"
    if not path.exists():
        raise SystemExit("no baseline here: run `trueline init --folder PATH` first")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        # An unreadable baseline is a broken checkout, not a retrieval regression.
        raise SystemExit(f"{path} is not readable as a baseline ({exc.__class__.__name__} at "
                         f"line {getattr(exc, 'lineno', '?')}). Re-init, or restore it from git.")


def paired_p(regressions: int, improvements: int) -> float:
    """One-sided exact binomial p for "more questions broke than recovered".

    If a corpus change is noise, every question that changes state is a coin flip, so
    the null is p=0.5 over the discordant pairs. This is McNemar's exact test, and it
    answers a different question from the aggregate: not "did the average move enough"
    but "is this distinguishable from chance on the same questions".
    """
    n = regressions + improvements
    if n == 0 or regressions == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(regressions, n + 1))
    return min(1.0, tail / (2 ** n))


def _dev(questions: list[dict], baseline: dict) -> list[dict]:
    sealed = set(baseline.get("sealed", []))
    return [q for q in questions if q["id"] not in sealed]


# ----------------------------------------------------------------------- init

def default_questions(docs: int) -> int:
    """How many questions a corpus of this size is worth asking.

    Forty is enough for a notebook and useless where a small regression flips a handful of
    questions: at 23 dev questions one flip is 4% and two are 9%, so a percentage threshold
    does all the work and a paired test has no power. Above a hundred documents the set
    grows with the corpus, up to a thousand questions, which is where a per-question
    test has enough to be significant on without the gate taking minutes.
    """
    # One question per document, floored for a notebook and capped where the gate stops
    # being cheap. Measured on a 254-note vault: docs//2 gave 61 questions covering 12% of
    # the notes, docs gave 188 covering 42%, and both gate in under half a second.
    # one and a half questions per document: the harder families draw on dates, values and
    # identifiers, which not every corpus has, so the limit has to be a little larger than the
    # document count for the set to keep covering the same share of notes
    return max(40, min(1000, int(docs * 1.5)))


def init(folder: str, limit: int = 0, state: Path = STATE, force: bool = False,
         full: bool = False, retriever=None, retriever_name: str = "bm25", exclude=()) -> dict:
    if full and not dense.available():
        raise SystemExit("--full needs an embedding backend: `pip install .[dense]`. Without one "
                         "the baseline would record a backend it never ran.")
    if (state / "baseline.json").exists() and not force:
        raise SystemExit(f"a baseline already exists in {state}: pass --force to replace it")
    state.mkdir(parents=True, exist_ok=True)
    snap = snapshot(folder, state, exclude=exclude)
    if not snap["docs"]:
        raise SystemExit(f"no readable documents under {snap['folder']}: this reads Markdown, text, HTML, docx, PDF, source code and transcripts")
    if not limit:
        limit = default_questions(len(snap["docs"]))
    questions = qgen.generate(snap["docs"], limit=limit, seed=snap["digest"])
    if not questions:
        raise SystemExit("could not build a question set from this corpus")
    dev, sealed, split_digest = qgen.split(questions)
    (state / "questions.jsonl").write_text(
        "\n".join(json.dumps(q, ensure_ascii=False) for q in questions) + "\n", encoding="utf-8")

    corpus = Corpus(snap["dir"])
    dev_qs = [q for q in questions if q["id"] in set(dev)]
    scored = {arm: score(corpus, dev_qs, arm, retriever=retriever) for arm, _ in FAST_ARMS}
    embedder = dense.configured()
    if full and dense.available():
        index = dense.DenseIndex(corpus, cache_path=state / "embeddings.json")
        for arm, _ in (("B", "dense"), ("D", "hybrid")):
            scored[arm] = score(corpus, dev_qs, arm, K, index)
    baseline = {
        "created": datetime.now().isoformat(timespec="seconds"),
        "exclude": sorted(set(exclude)),
        "folder": snap["folder"], "digest": snap["digest"], "docs": len(snap["docs"]),
        # a note with no date of its own never answers a recency question; recorded so a
        # thin recency family is explainable rather than mysterious
        "undated": sum(1 for d in snap["docs"] if not d.get("date")),
        "questions": len(questions), "dev": dev, "sealed": sealed, "split_digest": split_digest,
        "k": K, "bm25": {"k1": BM25_K1, "b": BM25_B}, "arms": {arm: {"recall@k": s["recall@k"], "passed": s["passed"], "n": s["n"]}
                         for arm, s in scored.items()},
        "per_question": scored["C"]["per"], "doc_ids": [d["id"] for d in snap["docs"]],
        # a hash of each document's text, so the gate can tell a rename from a deletion:
        # the id is derived from the path, so a rename changes the id and nothing else
        "doc_hashes": {d["id"]: hashlib.sha1(d["text"].strip().encode("utf-8")).hexdigest()
                       for d in snap["docs"]},
        # recorded only when this baseline actually contains dense arms, so a lexical
        # baseline stays comparable on any machine
        "embedder": embedder if full else None,
        "latency": {"arm": "C", "median_ms": scored["C"]["median_ms"], "n": scored["C"]["n"]},
        "retriever": retriever_name,
        "per_question_full": {arm: scored[arm]["per"] for arm in ("B", "D") if arm in scored},
    }
    (state / "baseline.json").write_text(json.dumps(baseline, indent=2), encoding="utf-8")
    return {"snap": snap, "questions": questions, "baseline": baseline, "scored": scored}


# ------------------------------------------------------------------------ run

NO_RETRIEVAL = "no scored retrieval questions"
MORE_NOTES = ("For cross-note questions, state a subject in one note and discuss it in another note, "
              "then rebuild the baseline.")


def run(folder: str, state: Path = STATE, k: int = K, full: bool = False, exclude=()) -> dict:
    questions, baseline = load_questions(state), load_baseline(state)
    snap = snapshot(folder, state, exclude=exclude)
    corpus = Corpus(snap["dir"])
    dev_qs = _dev(questions, baseline)
    results = {}
    for arm, name in (arms_available() if full else FAST_ARMS):
        try:
            results[arm] = score(corpus, dev_qs, arm, k)
        except ImportError:
            continue
    fast = results["C"]
    return {"snap": snap, "questions": questions, "dev": dev_qs, "baseline": baseline,
            "results": results, "skipped": [n for a, n in FAST_ARMS + SLOW_ARMS if a not in results],
            "verdict": _verdict(results), "prescription": _prescription(dev_qs, fast, corpus, snap)}


def _verdict(results: dict) -> str:
    """Say which stack to use, with the number that decided it, and nothing else."""
    scores = {name: results[arm]["recall@k"] for arm, name in
              (("C", "bm25"), ("B", "dense"), ("D", "hybrid")) if arm in results}
    if not scores:
        return "no arm could run on this machine"
    if all(results[arm]["n"] == 0 for arm in results):
        return NO_RETRIEVAL
    singles = {n: s for n, s in scores.items() if n != "hybrid"}
    best_single = max(singles, key=lambda n: singles[n])
    if "hybrid" in scores:
        if scores["hybrid"] >= singles[best_single] - 0.01:
            return (f"use hybrid ({scores['hybrid']:.2f} recall@{K}): it matches or beats the best single "
                    f"retriever ({best_single} {singles[best_single]:.2f}) on this corpus, so the second "
                    f"index pays for itself.")
        return (f"use {best_single} alone ({singles[best_single]:.2f} recall@{K}) and skip fusion: hybrid "
                f"scored {scores['hybrid']:.2f}, which is below the best single retriever. Fusion costs "
                f"recall when one retriever is clearly stronger on this corpus.")
    return (f"use {best_single} alone ({singles[best_single]:.2f} recall@{K}). The dense arms are not "
            f"installed on this machine, so this verdict covers lexical retrieval only.")


def _prescription(dev_qs: list[dict], fast: dict, corpus: Corpus, snap: dict) -> list[str]:
    out = [] if fast["n"] else [MORE_NOTES]
    counting = [q for q in dev_qs if q["family"] == "counting"]
    if counting:
        cpass = sum(1 for q in counting if fast["per"][q["id"]].get("pass"))
        if cpass < len(counting):
            out.append(f"counting: {len(counting) - cpass} of {len(counting)} fail and no ranked list can "
                       f"count. The scanning tool answers {cpass} of {len(counting)} exactly. Route them.")
        else:
            out.append(f"counting: the scanning tool answers {cpass} of {len(counting)} exactly; keep it in "
                       f"front of retrieval for these, because ranking cannot count.")
    failed = [q for q in dev_qs if fast["per"][q["id"]].get("pass") is False
              and q["family"] not in {"counting"}]
    if failed:
        lens = [len(d.text.split()) for d in corpus.docs]
        median = statistics.median(lens) if lens else 0
        long_gold = 0
        for q in failed:
            for gid in q["sources"]:
                d = corpus.by_id.get(gid)
                if d and median and len(d.text.split()) > 2 * median:
                    long_gold += 1
        if long_gold:
            out.append(f"length: {long_gold} of the missed notes are more than twice the median note "
                       f"({int(median)} words). Chunk before indexing.")
        out.append(f"{len(failed)} retrieval questions miss the note that answers them. The note is in "
                   f"the corpus, so the ranking is what failed: `trueline explain <id>` names the mechanism.")
    dup_qs = []
    for q in failed:
        gold = [g for g in q["sources"] if g in corpus.by_id]
        if not gold:
            continue
        gwords = _words(corpus.by_id[gold[0]].text)
        if any(_jaccard(_words(d.text), gwords) >= 0.5 for d in corpus.docs if d.id != gold[0]):
            dup_qs.append(q)
    if dup_qs:
        r = rules.for_mechanism("near-duplicate dilution")
        n = len(dup_qs)
        out.append(f"duplicates: {n} missed note{'s' if n != 1 else ''} "
                   f"{'have' if n != 1 else 'has'} a near-identical copy in the corpus. {r['fix']} "
                   f"(basis: {r['basis']}, {r['source']})")
    if not out:
        out.append("nothing to fix: every dev question passes on the fast arms.")
    return out


# ----------------------------------------------------------------------- gate

def gate(folder: str, state: Path = STATE, k: int = K, tolerance: float = TOLERANCE,
         full: bool | None = None, baseline_ref: str | None = None, sample: int = 0,
         alpha: float = ALPHA, latency_factor: float = 0.0, retriever=None,
         retriever_name: str = "bm25", exclude=()) -> dict:
    """Gate a folder against a stored baseline.

    `full=None` means auto: gate every arm the machine can actually run, which is the
    honest default. An installed embedding backend is local and keyless (fastembed), so
    the dense arms cost time, not credentials. `full=False` is the fast path.
    """
    auto = full is None
    if auto:
        full = dense.available()
    if baseline_ref:
        questions, baseline = load_from_ref(baseline_ref, state)
    else:
        questions, baseline = load_questions(state), load_baseline(state)

    if sorted(set(exclude)) != baseline.get("exclude", []):
        raise SystemExit(f"baseline --exclude patterns {baseline.get('exclude', [])!r} differ "
                         f"from {sorted(set(exclude))!r}. Use the same patterns or rebuild the baseline.")

    # 8. a run at a different k than the baseline is not a comparison
    baseline_k = baseline.get("k")
    if baseline_k and int(baseline_k) != int(k):
        raise SystemExit(f"this baseline was scored at k={baseline_k}, so a run at k={k} is not a "
                         f"comparison. Drop --k, or re-init the baseline: `trueline init` always builds k=5.")

    snap = snapshot(folder, state, exclude=exclude)
    corpus = Corpus(snap["dir"])
    dev_qs = _dev(questions, baseline)
    if sample and sample < 20:
        # A sample of one or two questions cannot distinguish a regression from noise: one
        # flipped question out of one is p=1.0 under the paired test, and the aggregate guard
        # has nothing to average. Refusing is better than a flag that hides a regression.
        raise SystemExit(f"--sample {sample} is too small to decide anything: a flipped question "
                         f"in a sample of that size is indistinguishable from noise. Use --sample 20 "
                         f"or more, or drop the flag to gate every dev question.")
    if sample and sample < len(dev_qs):
        # Deterministic sample: same questions every run, so two runs stay comparable.
        dev_qs = sorted(dev_qs, key=lambda q: hashlib.sha256(q["id"].encode()).hexdigest())[:sample]
    base_ids = set(baseline["doc_ids"])
    now_ids = {d["id"] for d in snap["docs"]}   # hoisted: rebuilding this per document is O(n^2)
    added = [d for d in snap["docs"] if d["id"] not in base_ids]
    removed = [i for i in baseline["doc_ids"] if i not in now_ids]

    # A removed id whose text still exists under a new id is a rename, not a deletion: the
    # question follows its content. Anything else is the ground truth leaving the corpus.
    now_hashes = {d["id"]: hashlib.sha1(d["text"].strip().encode("utf-8")).hexdigest()
                  for d in snap["docs"]}
    by_hash = {}
    for did, h in now_hashes.items():
        if did not in base_ids:
            by_hash.setdefault(h, did)
    base_hashes = baseline.get("doc_hashes") or {}
    renamed = {old_id: by_hash[h] for old_id, h in base_hashes.items()
               if old_id in removed and h in by_hash}
    if renamed:
        dev_qs = [dict(q, sources=[renamed.get(s, s) for s in q.get("sources", [])])
                  for q in dev_qs]
    lost = [q for q in dev_qs if q.get("sources") and not (set(q["sources"]) & now_ids)]

    # A different embedding backend is a different instrument, not a regression: the dense
    # arms cannot be compared at all, so they are dropped from this run and the gate says
    # which ones it skipped. Failing here would make the first gate anyone runs against a
    # committed baseline a false alarm on a corpus that never moved.
    was_embedder, cur_embedder = baseline.get("embedder"), dense.configured()
    embedder_changed = bool(was_embedder) and was_embedder != cur_embedder

    # A different retriever is a different measuring instrument, not a regression. Grading it
    # would exit 1 on a corpus that never moved, so it stops here: exit 2, nothing graded.
    was_retriever = baseline.get("retriever", "bm25")
    if was_retriever != retriever_name:
        raise SystemExit(f"the baseline was built with {was_retriever} and this run uses "
                         f"{retriever_name}. A different retriever is a different instrument, so "
                         f"the numbers are not comparable: re-init with the retriever you want to "
                         f"hold, or gate without --retriever.")

    arms: list[tuple[str, str]] = [("C", "bm25")]
    index = None
    dense_note = ""
    if full and embedder_changed:
        dense_note = (f"dense arms not gated: the baseline was built with {was_embedder} and this "
                      f"machine has {cur_embedder}. Re-init with the backend you want to hold.")
    elif full and not dense.available():
        dense_note = ("the dense arms need a model: `pip install 'trueline-gate[dense]'` and rerun "
                      "with --full")
    elif full and not baseline.get("per_question_full"):
        dense_note = ("no dense baseline stored: run `trueline init --full` once on the model "
                      "you trust, then gate --full compares against it")
    elif full:
        # the index costs a model download, so it is built only when the baseline has dense
        # arms to compare against
        index = dense.DenseIndex(corpus, cache_path=state / "embeddings.json")
        arms += [("B", "dense"), ("D", "hybrid")]

    now = {arm: score(corpus, dev_qs, arm, k, index, retriever=retriever) for arm, _ in arms}

    failures: list[str] = []
    warnings: list[str] = []
    deltas: dict[str, dict] = {}
    for arm, _ in arms:
        before = baseline["arms"].get(arm, {}).get("recall@k")
        after = now[arm]["recall@k"]
        if before is None:
            continue
        if sample and sample < len(baseline.get("dev", [])):
            # Both sides are computed over the same questions: those the baseline scored and
            # this run scored, on the sampled set. Otherwise the denominators differ and a
            # sampled run can hide a regression behind a larger one.
            stored = (baseline.get("per_question_full", {}).get(arm)
                      if arm != "C" else baseline.get("per_question"))
            if stored:
                seen = [q["id"] for q in dev_qs
                        if q["id"] in stored and q["id"] in now[arm]["per"]
                        and now[arm]["per"][q["id"]].get("pass") is not None]
                if seen:
                    before = sum(1 for qid in seen if stored[qid].get("pass")) / len(seen)
                    after = sum(1 for qid in seen if now[arm]["per"][qid].get("pass")) / len(seen)
        deltas[arm] = {"before": before, "after": after, "delta": round(after - before, 3)}
        if after < before - tolerance:
            failures.append(f"arm {arm} recall@{k} fell {before:.2f} -> {after:.2f}")

    # Latency is reported always and only fails the gate when the caller names a factor.
    # Timing on a shared runner is noisy; a check that flaps is worse than no check.
    latency: dict = {"baseline_ms": None, "now_ms": now["C"].get("median_ms"), "ratio": None,
                     "failed": False}
    recorded = (baseline.get("latency") or {}).get("median_ms")
    if recorded and latency["now_ms"]:
        latency["baseline_ms"] = recorded
        latency["ratio"] = round(latency["now_ms"] / recorded, 2)
        if latency_factor and latency["ratio"] > latency_factor:
            latency["failed"] = True
            failures.append(f"median retrieval time {recorded:.2f} ms -> {latency['now_ms']:.2f} ms "
                            f"({latency['ratio']:.1f}x, factor {latency_factor})")

    by_question: dict[str, tuple[dict, str]] = {}
    for arm, _ in arms:
        stored = (baseline["per_question_full"].get(arm, {}) if arm != "C"
                  else baseline["per_question"])
        for q in dev_qs:
            if stored.get(q["id"], {}).get("pass") is True and now[arm]["per"][q["id"]].get("pass") is False:
                by_question.setdefault(q["id"], (q, arm))
    regressed = list(by_question.values())

    # A count that moved because the corpus grew is not a regression, it is arithmetic.
    # It only fails the gate when the move is not explained by what was added: a count
    # that fell, or one that rose by more than the added documents account for.
    explained, unexplained = [], []
    for q, arm in regressed:
        if q["family"] != "counting":
            unexplained.append((q, arm))
            continue
        try:
            was_n, now_n = int(q["answer"]), int(now["C"]["per"][q["id"]].get("got") or 0)
        except (TypeError, ValueError):
            unexplained.append((q, arm))
            continue
        mentions = sum(1 for d in added if _counts(q, d))
        if now_n >= was_n and (now_n - was_n) <= mentions:
            explained.append({"id": q["id"], "question": q["question"], "was": was_n,
                              "now": now_n, "added_mentions": mentions})
        else:
            unexplained.append((q, arm))
    # A question whose source document is gone is not a statistical question. The paired test
    # asks "is this change distinguishable from noise"; this asks whether the ground truth is
    # still in the corpus. Only the second is a fact, so it fails here regardless of p and of
    # the aggregate tolerance. A rename is not this: it was followed above.
    if renamed:
        rename_note = (f"{len(renamed)} document(s) were renamed rather than removed: their text is "
                       f"still in the corpus under a new path, so the questions that came from them "
                       f"followed the content instead of failing")
    else:
        rename_note = ""
    if lost:
        for q in lost:
            regressed.append((q, "C"))
        failures.append(f"{len(lost)} question(s) lost their source document: "
                        f"{', '.join(q['id'] for q in lost[:5])}"
                        f"{'...' if len(lost) > 5 else ''}. That is the ground truth leaving the "
                        f"corpus, not a retrieval change, so it fails whatever the statistics say. "
                        f"Restore the note, or retire the question with `trueline init --force`.")

    regressed = unexplained

    # The decision is the paired test or the aggregate, and nothing else. A question that
    # flips is evidence, not a verdict: with a large tolerance and a small question set, one
    # flip is exactly what noise looks like, so it is reported and does not fail the build.
    # The aggregate guard above is the other half: it fails on a broad shallow slide that
    # never reaches significance question by question.
    unexplained_ids = {q["id"] for q, _ in regressed}
    paired: dict[str, dict] = {}
    for arm, _ in arms:
        stored = (baseline["per_question_full"].get(arm, {}) if arm != "C"
                  else baseline["per_question"])
        broke = recovered = 0
        for q in dev_qs:
            was = stored.get(q["id"], {}).get("pass")
            is_now = now[arm]["per"][q["id"]].get("pass")
            if was is True and is_now is False and q["id"] in unexplained_ids:
                broke += 1
            elif was is False and is_now is True:
                recovered += 1
        p = paired_p(broke, recovered)
        paired[arm] = {"regressed": broke, "recovered": recovered,
                       "discordant": broke + recovered, "p": round(p, 4), "alpha": alpha}
        if broke and p < alpha:
            failures.append(f"arm {arm}: {broke} questions went from pass to fail against "
                            f"{recovered} the other way, exact binomial p={p:.3f}")
        elif broke and not failures:
            warnings.append(f"arm {arm}: {broke} questions went from pass to fail against "
                            f"{recovered} the other way, p={p:.3f} at alpha={alpha}, which is "
                            f"not distinguishable from noise, and the aggregate is inside the "
                            f"tolerance. Reported, not a failure.")

    order = {"near-duplicate dilution": 0, "term flood": 1, "tag list": 2, "recency": 3, "length": 4,
             "ranking shift": 5, "note removed": 6, "not retrieved at any k": 7, "answer drift": 8}
    diagnoses = sorted((diagnose(q, baseline, corpus, snap, now, arm, index) for q, arm in regressed),
                       key=lambda d: (order.get(d["mechanism"], 9), d["id"]))
    causes: dict[str, list[dict]] = {}
    for d in diagnoses:
        causes.setdefault(d["mechanism"], []).append(d)

    same_corpus = baseline.get("digest") == snap["digest"]
    headroom = baseline["arms"].get("C", {}).get("recall@k", 0.0)
    if retriever is not None:
        # the causes are computed by counting and by BM25 ranking over the corpus, whatever
        # retriever produced the verdict; saying so is better than implying otherwise
        diagnosis_instrument = ("the causes below were computed with BM25 ranking and term "
                                "counting over the corpus, not with your retriever")
    else:
        diagnosis_instrument = ""
    # When the statistics cannot speak - too few questions, or a protocol cause like a note
    # that is simply gone - the verdict comes from the named cause. Saying that once is the
    # difference between a report and a contradiction.
    statistical = any(v.get("p", 1.0) < v.get("alpha", 0.05) for v in paired.values())
    aggregate = any(v.get("delta", 0.0) < -tolerance for v in deltas.values())
    if failures and not statistical and not aggregate:
        verdict_basis = ("the verdict comes from the cause named above: the paired test cannot "
                         "separate signal from noise on a set this small, and the aggregate is "
                         "inside tolerance. Both are reported for completeness, not as the reason.")
    else:
        verdict_basis = ""
    return {"verdict_basis": verdict_basis, "rename_note": rename_note,
            "diagnosis_instrument": diagnosis_instrument,
            "snap": snap, "baseline": baseline, "deltas": deltas, "regressed": regressed,
            "paired": paired, "alpha": alpha, "auto": auto, "latency": latency,
            "latency_factor": latency_factor, "k": k,
            "retriever": retriever_name,
            "explained_drift": explained, "headroom": headroom, "sampled": bool(sample),
            "baseline_ref": baseline_ref, "same_corpus": same_corpus,
            "diagnoses": diagnoses, "causes": causes, "added": added, "removed": removed,
            "failed": bool(failures), "failures": failures, "warnings": warnings,
            "tolerance": tolerance,
            "undated": sum(1 for d in snap["docs"] if not d.get("date")), "now": now,
            "questions": questions, "dev": dev_qs, "arms": arms, "dense_note": dense_note,
            "embedder": {"was": was_embedder, "now": cur_embedder, "changed": embedder_changed}}


def diagnose(q: dict, baseline: dict, corpus: Corpus, snap: dict,
             now: dict | None = None, arm: str = "C", index=None) -> dict:
    """Name the mechanism behind one question's failure, with the numbers that decide it."""
    base_per = baseline["per_question"].get(q["id"], {})
    base_ids = set(baseline["doc_ids"])
    cur_ids = {d["id"] for d in snap["docs"]}

    if q["family"] == "counting":
        got, how = count_answer(corpus, q["question"])
        was = q["answer"].strip()
        added_hits = sum(1 for d in snap["docs"] if d["id"] not in base_ids
                         and _counts(q, d))
        return {"id": q["id"], "question": q["question"], "mechanism": "answer drift", "rule": rules.for_mechanism("answer drift"),
                "detail": f"the baseline recorded {was}, the corpus now says {got} "
                          f"({added_hits} notes added since then mention it)",
                "fix": "re-init deliberately if the change is real; otherwise stop importing copies of notes",
                "was": was, "now": got}

    gold = [g for g in q["sources"] if g in corpus.by_id]
    if not gold:
        return {"id": q["id"], "question": q["question"], "mechanism": "note removed", "rule": rules.for_mechanism("note removed"),
                "detail": "the note this question was written from is no longer in the corpus",
                "fix": "restore the note, or retire the question with `trueline init --force`",
                "was": base_per.get("rank"), "now": None}

    gid = gold[0]
    gdoc = corpus.by_id[gid]
    if arm == "C" or index is None:
        ranked = [d for d, _ in search(corpus, "C", q["question"], k=max(50, K))]
    else:
        ranked = [d for d, _ in index.search(q["question"], 50)]
    rank = next((i for i, d in enumerate(ranked, 1) if d in set(gold)), None)
    above = ranked[: (rank - 1)] if rank else ranked[:K]
    new_above = [corpus.by_id[d] for d in above if d not in base_ids and d in corpus.by_id]
    qterms = _words(q["question"])
    gwords = _words(gdoc.text)

    dups = [(d, round(_jaccard(_words(d.text), gwords), 2)) for d in new_above
            if _jaccard(_words(d.text), gwords) >= 0.5]
    flood = [(d, round(len(qterms & _words(d.text)) / max(1, len(qterms)), 2)) for d in new_above
             if len(qterms & _words(d.text)) / max(1, len(qterms)) >= 0.6]
    longer = [d for d in new_above if len(d.text.split()) > 2 * max(1, len(gdoc.text.split()))]
    short_packed = [d for d in new_above
                    if len(d.text.split()) < 0.5 * max(1, len(gdoc.text.split()))
                    and len(qterms & _words(d.text)) >= 2]

    if dups:
        shares = ", ".join(f"{s:.0%}" for _, s in dups[:3])
        mech = "near-duplicate dilution"
        detail = (f"{len(dups)} documents added since the baseline sit above the gold note and share "
                  f"{shares} of their words with it")
    elif flood:
        shares = ", ".join(f"{s:.0%}" for _, s in flood[:3])
        mech = "term flood"
        detail = (f"{len(flood)} added notes contain {shares} of the question's words and answer none "
                  f"of it; the gold note is now at rank {rank}")
    elif short_packed:
        mech = "tag list"
        detail = (f"{len(short_packed)} added notes are shorter than half the gold note and carry "
                  f"{len(qterms & _words(short_packed[0].text))} of the question's terms, so a list of "
                  f"words outranks the note that uses them")
    elif q["family"] == "recency" and any((d.date or "") > (gdoc.date or "") for d in new_above):
        mech = "recency"
        newer = max((d.date or "" for d in new_above), default="")
        detail = (f"a note dated {newer} now ranks above the gold note from {gdoc.date}, so the answer "
                  f"to a question about what is current is coming from an older note")
    elif longer:
        mech = "length"
        detail = (f"{len(longer)} added notes are more than twice the length of the gold note and rank "
                  f"above it; BM25's length normalisation cannot absorb that")
    else:
        mech = "unclear"
        checked = (f"checked {len(new_above)} added documents above the gold note: none shares half its "
                   f"words with it, none carries 60% of the question's words, none is twice its length")
        detail = checked if rank else (f"the gold note is in the corpus but does not appear in the top 50 "
                                       f"(baseline rank {base_per.get('rank')}); {checked}")
    rule = rules.for_mechanism(mech)
    return {"id": q["id"], "question": q["question"], "mechanism": mech, "detail": detail,
            "fix": rule["fix"], "rule": rule, "was": base_per.get("rank"), "now": rank, "gold": gid,
            "gold_title": gdoc.title, "gold_date": gdoc.date,
            "above": [(corpus.by_id[d].title, corpus.by_id[d].date, d not in base_ids)
                      for d in above[:5] if d in corpus.by_id]}


def _counts(q: dict, doc: dict) -> bool:
    m = re.search(r"mention (.+?)\s*$", q["question"], re.I)
    return bool(m) and mentions(m.group(1), doc)

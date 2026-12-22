"""The whole command surface: five verbs. Four decide a verdict and one looks at answers.

    trueline init --folder PATH      build the questions, seal a split, store a baseline
    trueline run  --folder PATH      the arms, the verdict, the prescription
    trueline gate --folder PATH      compare with the baseline, exit 1 on regression
    trueline explain ID              which mechanism made one question fail
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path

from . import __version__, dense, regress, retrievers

# Exit codes are a contract the action and any wrapper depends on:
#   0  passed
#   1  retrieval regressed against the baseline
#   2  usage or configuration error (bad arguments, no baseline, unreadable folder)
PASS, REGRESSED, MISUSE = 0, 1, 2


def _pct(v: float | None) -> str:
    return "  -  " if v is None else f"{v:.2f}"


def cmd_init(a) -> int:
    retriever = retrievers.load(a.retriever) if getattr(a, "retriever", None) else None
    res = regress.init(a.folder, limit=a.questions, state=Path(a.state), force=a.force, full=a.full,
                       retriever=retriever, retriever_name=a.retriever or "bm25", exclude=a.exclude)
    b, qs = res["baseline"], res["questions"]
    print(f"trueline init  {a.folder}")
    print(f"  {b['docs']} documents, {b['questions']} questions "
          f"({len(b['dev'])} dev, {len(b['sealed'])} sealed, split {b['split_digest']})")
    if not any(s["n"] for s in res["scored"].values()):
        print(f"  {regress.NO_RETRIEVAL}. {regress.MORE_NOTES}")
    for arm in res["scored"]:
        s = res["scored"][arm]
        if not s["n"]:
            continue
        print(f"  arm {arm}  recall@{b['k']} {_pct(s['recall@k'])}   {s['passed']}/{s['n']} pass")
    print(f"  baseline stored in {a.state}/baseline.json, digest {b['digest']}")
    print("\n  next: commit the baseline, then run `trueline gate` in CI")
    return 0


def cmd_run(a) -> int:
    r = regress.run(a.folder, state=Path(a.state), k=a.k, full=a.full, exclude=a.exclude)
    snap, base = r["snap"], r["baseline"]
    print(f"trueline run  {a.folder}")
    print(f"  {len(snap['docs'])} documents, {len(r['dev'])} dev questions "
          f"(baseline from {base['created'][:16]}, {base['docs']} documents)")
    print(f"\n  arm  {'interface':<14} recall@{a.k}  answer in top-{a.k}  fails")
    for arm, name in regress.FAST_ARMS + regress.SLOW_ARMS:
        s = r["results"].get(arm)
        if not s:
            print(f"  {arm:<4} {name:<14} not run: pass --full with a local embedding model installed")
            continue
        if not s["n"]:
            print(f"  {arm:<4} {name:<14} {regress.NO_RETRIEVAL}")
            continue
        fails = s["n"] - s["passed"]
        print(f"  {arm:<4} {name:<14} {_pct(s['recall@k']):>8}  {_pct(s.get('answer_in_topk')):>14}  "
              f"{fails}/{s['n']}")
    c = r["results"]["C"]["counting"]
    print(f"\n  counting tool  {c['passed']}/{c['n']} exact, without ranking anything")
    print(f"\n  verdict: {r['verdict']}")
    print("\n  prescription:")
    for line in r["prescription"]:
        print(f"    - {line}")
    print(f"\n  {len(base['sealed'])} sealed questions untouched; "
          f"`trueline gate` compares the next run against this baseline")
    return 0


def cmd_gate(a) -> int:
    # Bad configuration is not a regression, and NaN/Infinity are not JSON numbers.
    for flag, value in (("--tolerance", a.tolerance), ("--alpha", a.alpha),
                        ("--latency-factor", a.latency_factor)):
        if not math.isfinite(value):
            raise SystemExit(f"{flag} must be finite")
    if a.tolerance < 0:
        raise SystemExit("--tolerance must be non-negative")
    if a.latency_factor < 0:
        raise SystemExit("--latency-factor must be non-negative")
    full = True if a.full else (False if a.fast else None)
    retriever = retrievers.load(a.retriever) if getattr(a, "retriever", None) else None
    g = regress.gate(a.folder, state=Path(a.state), k=a.k, tolerance=a.tolerance, full=full,
                     baseline_ref=a.baseline_ref, sample=a.sample, alpha=a.alpha,
                     latency_factor=a.latency_factor, retriever=retriever,
                     retriever_name=a.retriever or "bm25", exclude=a.exclude)
    snap, base = g["snap"], g["baseline"]
    if getattr(a, "report", None):
        from . import report
        written = report.write(g, a.report, folder=str(g["snap"]["folder"]))
        # stdout is JSON when --json is set, so the confirmation goes to stderr
        print(f"  report  {written}", file=sys.stderr if a.json else sys.stdout)

    if a.json:
        print(json.dumps({"unmatched_excludes": snap["summary"].get("unmatched_excludes", []),
                          "failed": g["failed"], "deltas": g["deltas"],
                          "regressed": [d["id"] for d in g["diagnoses"]],
                          "causes": {k: len(v) for k, v in g["causes"].items()},
                          "paired": g["paired"], "alpha": g["alpha"], "latency": g["latency"],
                          "retriever": g.get("retriever"),
                          
                          "added": len(g["added"]), "removed": len(g["removed"])}, indent=2))
        return 1 if g["failed"] else 0

    print(f"trueline gate  {a.folder}")
    src = f" from {g['baseline_ref']}" if g.get("baseline_ref") else ""
    print(f"  baseline {base['created'][:16]}  {base['docs']} docs  digest {base['digest']}{src}")
    print(f"  now      {len(snap['docs'])} docs  digest {snap['digest']}  "
          f"(+{len(g['added'])}, -{len(g['removed'])})")
    print()
    names = dict(regress.FAST_ARMS + regress.SLOW_ARMS)
    for arm, _ in g["arms"]:
        d = g["deltas"].get(arm)
        if not d:
            continue
        flag = "FAIL" if d["after"] < d["before"] - a.tolerance else "ok"
        print(f"  arm {arm}  {names.get(arm, arm):<14} recall@{a.k} {d['before']:.2f} -> {d['after']:.2f}   "
              f"{d['delta']:+.2f}   {flag}")
    if g.get("latency", {}).get("ratio") is not None:
        lat = g["latency"]
        verdict = "FAIL" if lat["failed"] else "reported only"
        print(f"  latency  median {lat['baseline_ms']:.2f} ms -> {lat['now_ms']:.2f} ms  "
              f"{lat['ratio']:.2f}x  ({verdict})")
    if g["paired"]:
        print()
        for arm, r in g["paired"].items():
            if r["discordant"]:
                verdict = ("distinguishable from noise" if r["p"] < r["alpha"]
                           else "not distinguishable from noise")
                if r["p"] >= r["alpha"] and any(v.get("delta", 0.0) < -a.tolerance
                                                for v in g["deltas"].values()):
                    verdict += "; the aggregate guard is what failed this run"
                print(f"  paired  arm {arm}  {r['regressed']} broke, {r['recovered']} recovered "
                      f"of {r['discordant']} questions that changed state  "
                      f"p={r['p']:.3f} (alpha {r['alpha']})  {verdict}")
            else:
                print(f"  paired  arm {arm}  no question changed state")
    if g.get("headroom", 1.0) < 0.5:
        print(f"  warning: the baseline itself scores {g['headroom']:.2f} recall@{a.k}, so most questions "
              f"already fail and the gate can only catch a fall from a pass. Fix retrieval first.")
    if g.get("sampled"):
        print(f"  sampled {len(g['dev'])} of the dev questions for time, deterministically")
    for w in g.get("warnings") or []:
        print(f"  warning: {w}")
    if g["same_corpus"] and not g.get("baseline_ref"):
        print("  note: the baseline was built from this exact corpus, so nothing has moved. "
              "On a pull request pass --baseline-ref <base branch>.")
    if g["dense_note"]:
        print(f"  {g['dense_note']}")
    if g.get("auto"):
        if len(g["arms"]) > 1:
            print(f"  auto  gating {', '.join(a for a, _ in g['arms'])}: a local embedding backend is installed")
        elif not dense.available():
            print("  auto  lexical only: no embedding backend installed, so the dense arms are not gated. "
                  "the `dense` extra (`pip install .[dense]`) adds them, offline after the first download")
        elif not g.get("dense_note"):
            print("  auto  lexical only: this baseline has no dense arms to compare against. "
                  "`trueline init --full` stores them, then the dense and hybrid arms are gated too")
    if g.get("rename_note"):
        print(f"  note  {g['rename_note']}")
    if g.get("verdict_basis"):
        print(f"  note  {g['verdict_basis']}")
    if g.get("diagnosis_instrument"):
        print(f"  note  {g['diagnosis_instrument']}")
    if g.get("undated"):
        print(f"  note  {g['undated']} document(s) carry no date of their own, so no recency "
              f"question is built from them: a file's modification time says when this "
              f"checkout wrote it, not when the note was written, and using it would change "
              f"the digest on a fresh clone. Put a date in the note to have it answer one.")
    if g["embedder"]["changed"]:
        print(f"  embedding model {g['embedder']['was']} -> {g['embedder']['now']}")
    print()
    if not g["failed"]:
        if g.get("warnings"):
            print("  no regression the guards can tell from noise; the warning above says "
                  "what flipped")
        else:
            print("  no regression: every dev question that passed still passes")
        return 0

    if g.get("explained_drift"):
        print(f"  {len(g['explained_drift'])} counting answer(s) moved because the corpus grew, "
              f"which is arithmetic, not a regression: "
              + ", ".join(f"{d['was']} to {d['now']} ({d['added_mentions']} added notes mention it)"
                          for d in g["explained_drift"][:3]))
        print("  re-baseline deliberately if the new counts are the ones you want to hold")
        print()
    if g["regressed"]:
        print(f"  {len(g['regressed'])} of {len(g['dev'])} dev questions regressed, "
              f"{len(g['causes'])} causes:")
        for mech, items in g["causes"].items():
            first = items[0]
            print(f"    {len(items):>2}  {mech:<26} {first['detail']}")
        print("\n  first failure:")
        first = g["diagnoses"][0]
        print(f"    {first['id']}  {first['question']}")
        print(f"    {first['detail']}")
        print(f"    fix: {first['fix']}")
        r = first.get("rule") or {}
        if r:
            print(f"    basis: {r['basis']} ({r['source']})")
    else:
        print("  no question changed state, but the run is not clean:")
        for f in g["failures"]:
            print(f"    - {f}")
    print("\n  exit 1: retrieval regressed against the stored baseline. "
          "`trueline explain <id>` for one question.")
    return 1


def cmd_answers(a) -> int:
    """Answer-level metrics. Never part of the gate: the fast path stays keyless."""
    state = Path(a.state)
    snap = regress.snapshot(a.folder, state, exclude=a.exclude)
    if not snap["docs"]:
        raise SystemExit(f"no readable notes under {snap['folder']}")
    corpus = regress.Corpus(snap["dir"])
    questions = regress.load_questions(state)
    baseline = regress.load_baseline(state)
    dev = [q for q in questions if q["id"] not in set(baseline.get("sealed", []))]
    dev = sorted(dev, key=lambda q: hashlib.sha256(q["id"].encode()).hexdigest())[:a.limit]

    from .answers import answer_one
    rows = [(q, answer_one(corpus, "C", q, k=a.k)) for q in dev]
    total = max(1, len(rows))
    refused = sum(1 for _, r in rows if r.get("refused"))
    def gold_of(q: dict) -> list[str]:
        return list(q.get("sources") or ([q["gold"]] if q.get("gold") else []))

    cited_gold = sum(1 for q, r in rows if set(gold_of(q)) & set(r.get("cited") or []))
    answer_in_text = sum(1 for q, r in rows
                         if str(q.get("answer", "")).lower() in str(r.get("text", "")).lower())

    judged = None
    if a.judge:
        from . import llm
        if not llm.available():
            raise SystemExit("--judge needs a model: set TRUELINE_LLM_URL to an OpenAI-compatible "
                             "endpoint. Nothing else in this tool needs one.")
        judged = []
        for _, r in rows:
            judged.append(llm.chat([
                {"role": "system", "content": "Grade whether the answer is supported by the context. "
                                              "Reply with one word: yes, partial or no."},
                {"role": "user", "content": f"Question: {r['question']}\nContext: {r.get('context', '')}"
                                            f"\nAnswer: {r.get('answer', '')}"},
            ]).strip().lower())

    if a.json:
        print(json.dumps({"unmatched_excludes": snap["summary"].get("unmatched_excludes", []),
                          "questions": len(rows), "refused": refused,
                          "cited_the_gold_note": cited_gold, "answer_in_the_text": answer_in_text,
                          "judged": judged}, indent=2))
    else:
        print(f"trueline answers  {snap['folder']}")
        print(f"  {len(rows)} dev questions, arm C, k={a.k}")
        print(f"  answered rather than refused:   {len(rows) - refused}/{len(rows)}")
        print(f"  cited the note the answer came from: {cited_gold}/{len(rows)}  ({cited_gold / total:.2f})")
        print(f"  answer text present verbatim:   {answer_in_text}/{len(rows)}  ({answer_in_text / total:.2f})")
        if judged:
            yes = sum(1 for v in judged if v.startswith("yes"))
            part = sum(1 for v in judged if v.startswith("partial"))
            print(f"  judged: {yes} yes, {part} partial, {len(judged) - yes - part} no")
        print("  note: this verb is not part of gate; the gate itself never needs a model.")
    return 0


def cmd_explain(a) -> int:
    state = Path(a.state)
    questions = {q["id"]: q for q in regress.load_questions(state)}
    if a.question_id not in questions:
        near = [qid for qid in questions if a.question_id.lower() in qid.lower()]
        raise SystemExit(f"unknown question {a.question_id!r}" + (f"; did you mean {near[0]}?" if near else ""))
    q = questions[a.question_id]
    base = regress.load_baseline(state)
    snap = regress.snapshot(a.folder, state, exclude=base.get("exclude", []))
    corpus = regress.Corpus(snap["dir"])
    d = regress.diagnose(q, base, corpus, snap)
    was = base["per_question"].get(q["id"], {})
    print(f"trueline explain  {q['id']}")
    print(f"  question  {q['question']}")
    print(f"  answer    {q['answer'][:160]}")
    if q.get("sources"):
        gid = q["sources"][0]
        doc = corpus.by_id.get(gid)
        where = f"{doc.title!r} ({doc.date})" if doc else "the note is gone"
        print(f"  gold      {gid}  {where}")
    print(f"  baseline  {'pass' if was.get('pass') else 'fail'}  rank {was.get('rank', '-')}")
    now = d.get("now")
    print(f"  now       {'rank ' + str(now) if now else 'not retrieved'}")
    print(f"\n  cause     {d['mechanism']}")
    print(f"  {d['detail']}")
    print(f"  fix       {d['fix']}")
    rule = d.get("rule") or {}
    if rule:
        print(f"  basis     {rule['basis']}: {rule['evidence']}")
        print(f"  source    {rule['source']}")
    if d.get("above"):
        print("\n  ranked above the gold note:")
        for title, dt, is_new in d["above"][:5]:
            print(f"    {'new ' if is_new else 'old '} {dt}  {title}")
    return 0




def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="trueline", description="a regression test for retrieval")
    ap.add_argument("--state", default=str(regress.STATE), help="where the baseline lives (default .trueline)")
    sub = ap.add_subparsers(dest="verb", required=True)

    p = sub.add_parser("init", help="build questions, seal a split, store a baseline")
    p.add_argument("--exclude", action="append", default=[], metavar="PATTERN",
                   help="skip relative paths matching a case-sensitive glob (repeatable)")
    p.add_argument("--folder", required=True)
    p.add_argument("--questions", type=int, default=0,
                   help="how many questions to build; 0 scales it with the corpus (40 up to a "
                        "hundred documents, then half the document count, capped at 1000)")
    p.add_argument("--force", action="store_true", help="replace an existing baseline")
    p.add_argument("--full", action="store_true",
                   help="also store a dense and hybrid baseline (needs the dense extra)")
    p.add_argument("--retriever", default=None,
                   help="module:factory returning an object with search(query, k); gate your "
                        "own retriever instead of the built-in BM25")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("run", help="the arms, the verdict, the prescription")
    p.add_argument("--exclude", action="append", default=[], metavar="PATTERN",
                   help="skip relative paths matching a case-sensitive glob (repeatable)")
    p.add_argument("--folder", required=True)
    p.add_argument("--k", type=int, default=regress.K)
    p.add_argument("--full", action="store_true",
                   help="also run the arms that need a local embedding model (slow, not offline)")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("gate", help="compare with the baseline, exit 1 on regression")
    p.add_argument("--exclude", action="append", default=[], metavar="PATTERN",
                   help="skip relative paths matching a case-sensitive glob (repeatable)")
    p.add_argument("--folder", required=True)
    p.add_argument("--k", type=int, default=regress.K)
    p.add_argument("--tolerance", type=float, default=regress.TOLERANCE,
                   help="the aggregate guard: how much recall may drop before the gate fails")
    p.add_argument("--alpha", type=float, default=regress.ALPHA,
                   help="the paired test: significance for a per-question change to count as real")
    p.add_argument("--latency-factor", type=float, default=0.0,
                   help="fail when median retrieval time grows by more than this factor, e.g. 3; "
                        "0 reports the ratio without failing, which is the default because a "
                        "shared CI runner is noisy")
    p.add_argument("--full", action="store_true",
                   help="gate the dense and hybrid arms; this is the default when a local "
                        "embedding backend is installed")
    p.add_argument("--fast", action="store_true",
                   help="lexical only, for a per-push check that must stay quick")
    p.add_argument("--retriever", default=None,
                   help="module:factory returning an object with search(query, k); gate your "
                        "own retriever instead of the built-in BM25")
    p.add_argument("--baseline-ref", default=None,
                   help="read the baseline and questions from this git ref, e.g. origin/main; "
                        "required on a pull request, or the branch is compared with itself")
    p.add_argument("--sample", type=int, default=0,
                   help="score at most N dev questions, chosen by hash; for very large corpora")
    p.add_argument("--report", default=None,
                   help="write the verdict as a file: .html for a dark page a human can read, "
                        ".md for a pull request comment")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_gate)

    p = sub.add_parser("answers", help="answer-level metrics, opt-in and separate from the gate")
    p.add_argument("--exclude", action="append", default=[], metavar="PATTERN",
                   help="skip relative paths matching a case-sensitive glob (repeatable)")
    p.add_argument("--folder", required=True, help="the folder to answer questions from")
    p.add_argument("--k", type=int, default=regress.K, help="how many documents to read per question")
    p.add_argument("--limit", type=int, default=40, help="how many dev questions to answer")
    p.add_argument("--judge", action="store_true",
                   help="also ask a model to grade the answers (needs TRUELINE_LLM_URL)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_answers)

    p = sub.add_parser("explain", help="which mechanism made one question fail")
    p.add_argument("question_id")
    p.add_argument("--folder", required=True)
    p.set_defaults(fn=cmd_explain)

    ap.add_argument("--version", action="version", version=f"trueline {__version__}")
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except SystemExit as exc:            # a configuration error, not a verdict
        if isinstance(exc.code, int):
            return exc.code
        if exc.code:
            print(exc.code, file=sys.stderr)
        return MISUSE


if __name__ == "__main__":
    sys.exit(main())

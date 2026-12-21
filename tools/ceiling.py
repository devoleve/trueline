"""How much of a recall number is retrieval, and how much is the question set.

A question is a retrieval test only if the corpus can tell the right note from the others.
When more documents contain every content word of a question than there are places in the
top k, the gold note is in a tie, and no ranking can decide it: the retriever returns k of
the tied documents and the question is a coin flip weighted by how many are tied. A recall
number that counts those questions is partly a measurement of how many ties the corpus
happens to have.

This counts them, per corpus, without changing anything:

    python -m tools.ceiling --folder demo/corpus-v1
    python -m tools.ceiling --folder demo/corpus-v1 --folder fixtures/quotes

For every question the lexical arm scores (counting and absent questions are not ranked, so
they are left out) it counts the documents that contain all of the question's content words,
where a content word is a word of four letters or more that is not a question word: the same
definition `trueline_gate/answers.py` uses to pick the sentence an answer comes from. A
question whose match count is above k is in a tie; a question whose match count is k or below
is one a ranking can decide.

    can decide      recall@5 on the questions that are not in a tie
    expected        what recall@5 averages to if every tie breaks at random: min(1, k/matches)

The gap between recall@5 on the questions a ranking can decide and 1.00 is retrieval
headroom. The gap between that and the headline recall is the question set, and no retriever
can close it.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRUELINE = [sys.executable, str(ROOT / "trueline")]
K = 5


def _tokenize(text: str) -> set[str]:
    from trueline_gate.bm25 import tokenize
    return set(tokenize(text))


def _content(question: str) -> set[str]:
    from trueline_gate.answers import content_terms
    return content_terms(question)


def measure(folder: Path) -> dict:
    state = Path(tempfile.mkdtemp(prefix="trueline-ceiling-")) / "state"
    r = subprocess.run([*TRUELINE, "--state", str(state), "init", "--folder", str(folder)],
                       cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"{folder}: init failed\n{r.stdout}{r.stderr}")
    questions = [json.loads(line) for line in
                 (state / "questions.jsonl").read_text().splitlines() if line.strip()]
    docs = [json.loads(line) for line in
            (state / "corpus" / "documents.jsonl").read_text().splitlines() if line.strip()]
    baseline = json.loads((state / "baseline.json").read_text())
    tokens = {d["id"]: _tokenize(f"{d['title']} {d['text']}") for d in docs}

    rows = []
    sealed = set(baseline.get("sealed", []))
    for q in questions:
        if q["family"] in {"counting", "absent"} or q["id"] in sealed:
            continue
        words = _content(q["question"])
        matches = sum(1 for i, t in tokens.items() if words and words <= t)
        scored = baseline["per_question"].get(q["id"], {})
        rows.append({"id": q["id"], "family": q["family"], "question": q["question"],
                     "matches": matches, "pass": bool(scored.get("pass")),
                     "ceiling": 1.0 if not matches else min(1.0, K / matches)})
    if not rows:
        raise SystemExit(f"{folder}: no ranked questions in this question set")

    tied = [r for r in rows if r["matches"] > K]
    decided = [r for r in rows if r["matches"] <= K]
    return {
        "folder": str(folder), "documents": len(docs), "questions": len(questions),
        "scored": len(rows), "k": K,
        "recall_at_k": round(sum(1 for r in rows if r["pass"]) / len(rows), 3),
        "expected": round(sum(r["ceiling"] for r in rows) / len(rows), 3),
        "tied": len(tied),
        "tied_passed": sum(1 for r in tied if r["pass"]),
        "decided": len(decided),
        "decided_passed": sum(1 for r in decided if r["pass"]),
        "decided_recall": round(sum(1 for r in decided if r["pass"]) / len(decided), 3) if decided else None,
        "by_family": dict(Counter(r["family"] for r in rows)),
        "match_counts": dict(sorted(Counter(min(r["matches"], 40) for r in rows).items())),
        "widest_ties": sorted(rows, key=lambda r: -r["matches"])[:3],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--folder", action="append", required=True,
                    help="corpus to measure; repeat for several")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    results = [measure(Path(f).expanduser().resolve()) for f in a.folder]
    if a.json:
        print(json.dumps(results, indent=2))
        return 0
    for m in results:
        print(f"\n{m['folder']}")
        print(f"  {m['documents']} documents, {m['questions']} questions, "
              f"{m['scored']} scored by the lexical arm {m['by_family']}")
        print(f"  recall@{m['k']} {m['recall_at_k']:.2f}")
        print(f"  in a tie wider than {m['k']} notes: {m['tied']} of {m['scored']} questions "
              f"({m['tied_passed']} passed, which is luck rather than ranking)")
        print(f"  a ranking can decide: {m['decided']} questions, "
              f"{m['decided_passed']} passed ({m['decided_recall']:.2f})")
        print(f"  expected recall@{m['k']} if every tie broke at random: {m['expected']:.2f}")
        for r in m["widest_ties"]:
            if r["matches"] > m["k"]:
                print(f"    {r['matches']:>3} notes match  {r['question'][:70]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

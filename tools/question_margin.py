"""How much of the question set is answerable by plain word overlap.

The gate's claim is that it measures retrieval. A question whose gold note is also the note
with the most words in common with the question does not measure that: a bag of words answers
it, so the question cannot separate a good retriever from a bad one, and when it flips it tells
you nothing about ranking.

This tool states the weakness as a number, per corpus, so a change to the generator has to move
it rather than assert it:

    python -m tools.question_margin --folder demo/corpus-v1

For every generated question that has a gold note (absent and counting questions cannot be
scored this way) it computes, over question words minus stopwords and short words:

    gold    the share of the question's words that appear in the gold note
    best    the highest share any other document reaches
    margin  gold - best; 0 means another note is just as lexically plausible
    rank    1 when no other document scores higher than the gold note

A question is called trivially answerable when the gold note ranks first by overlap and the
margin is at least --margin (0.2 by default). The point of the number is the share of the set
that is trivial: the lower it is, the more of the set is asking about something other than
which words are shared.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRUELINE = str(ROOT / "trueline")
WORD = re.compile(r"[a-z0-9][a-z0-9'_-]{2,}")
STOP = set("""the a an and or but if then than that this these those i me my we our you your he she
it its of to in on for with at by from as is are was were be been being do does did have has had
not no so very just about what when where which who how why there their them they can could should
would will may might must also into over under more most some any all each other after before
between during while because still only even every""".split())


def words(text: str) -> set[str]:
    return {w for w in WORD.findall(text.lower()) if w not in STOP}


def measure(folder: Path, margin: float = 0.2) -> dict:
    state = Path(tempfile.mkdtemp(prefix="trueline-margin-")) / "state"
    r = subprocess.run([TRUELINE, "--state", str(state), "init", "--folder", str(folder)],
                       cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"{folder}: init failed\n{r.stdout}{r.stderr}")
    questions = [json.loads(line) for line in
                 (state / "questions.jsonl").read_text().splitlines() if line.strip()]
    docs = {d["id"]: d for d in
            (json.loads(line) for line in
             (state / "corpus" / "documents.jsonl").read_text().splitlines() if line.strip())}
    baseline = json.loads((state / "baseline.json").read_text())
    doc_words = {i: words(f"{d['title']} {d['text']}") for i, d in docs.items()}

    rows = []
    for q in questions:
        if q["family"] in {"absent", "counting"} or not q.get("sources"):
            continue
        q_words = words(q["question"])
        gold = [s for s in q["sources"] if s in doc_words]
        if not q_words or not gold:
            continue
        share = {i: len(q_words & w) / len(q_words) for i, w in doc_words.items()}
        best_gold = max(share[i] for i in gold)
        others = sorted((share[i] for i in doc_words if i not in gold), reverse=True)
        best_other = others[0] if others else 0.0
        rows.append({"id": q["id"], "family": q["family"], "question": q["question"],
                     "gold": round(best_gold, 3), "best_other": round(best_other, 3),
                     "margin": round(best_gold - best_other, 3),
                     "rank": 1 + sum(1 for s in others if s > best_gold)})

    n = len(rows)
    top = [r for r in rows if r["rank"] == 1]
    trivial = [r for r in top if r["margin"] >= margin]
    return {
        "folder": str(folder), "questions": len(questions), "scored": n,
        "recall_at_5": baseline["arms"]["C"]["recall@k"],
        "top_by_overlap": len(top),
        "top_by_overlap_share": round(len(top) / n, 3) if n else None,
        "trivial": len(trivial),
        "trivial_share": round(len(trivial) / n, 3) if n else None,
        "by_family": dict(Counter(r["family"] for r in trivial)),
        "margin_threshold": margin,
        "easiest": sorted(rows, key=lambda r: -r["margin"])[:3],
        "hardest": sorted(rows, key=lambda r: r["margin"])[:3],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--folder", action="append", required=True,
                    help="corpus to measure; repeat for several")
    ap.add_argument("--margin", type=float, default=0.2,
                    help="margin above which a top-ranked question counts as trivial")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    results = [measure(Path(f).expanduser().resolve(), a.margin) for f in a.folder]
    if a.json:
        print(json.dumps(results, indent=2))
        return 0
    for m in results:
        print(f"\n{m['folder']}")
        print(f"  {m['questions']} questions, {m['scored']} scored by overlap, "
              f"recall@5 {m['recall_at_5']}")
        print(f"  gold note is top by word overlap: {m['top_by_overlap']}/{m['scored']} "
              f"({m['top_by_overlap_share']:.0%})")
        print(f"  trivially answerable (top, margin >= {m['margin_threshold']}): "
              f"{m['trivial']}/{m['scored']} ({m['trivial_share']:.0%})  {m['by_family']}")
        for r in m["easiest"]:
            print(f"    easiest  {r['family']:<10} {r['margin']:+.2f}  {r['question'][:70]}")
        for r in m["hardest"]:
            print(f"    hardest  {r['family']:<10} {r['margin']:+.2f}  {r['question'][:70]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

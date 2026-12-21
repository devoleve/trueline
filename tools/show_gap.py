"""Show the case the aggregate threshold misses and the paired test catches.

Builds the wide synthetic corpus, baselines it, then floods five of the gold notes with
eight short term-flood notes each: a real failure mode (an index dump full of the same
words) at a size small enough that the 5% aggregate drop stays under its tolerance. The
paired test on the same questions does not miss it.

    python -m tools.show_gap

Nothing here is tuned to a result: the corpus comes from tools/make_wide with a fixed
seed, the five gold notes are the first five passing questions in baseline order, and
the flood is the same shape the demo corpus uses.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRUELINE = [sys.executable, str(ROOT / "trueline")]


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="trueline-gap-"))
    notes = tmp / "notes"
    subprocess.run([sys.executable, "-m", "tools.make_wide", "--notes", "4000", "--out", str(notes)],
                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    state = tmp / "state"
    subprocess.run([*TRUELINE, "--state", str(state), "init", "--folder", str(notes)],
                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL)

    docs = {d["id"]: d for d in
            (json.loads(l) for l in (state / "corpus" / "documents.jsonl").read_text().splitlines() if l.strip())}
    qs = [json.loads(l) for l in (state / "questions.jsonl").read_text().splitlines() if l.strip()]
    baseline = json.loads((state / "baseline.json").read_text())
    golds = []
    for q in qs:
        if baseline["per_question"].get(q["id"], {}).get("pass") and q["sources"]:
            d = docs.get(q["sources"][0])
            if d:
                p = Path(d["path"])
                golds.append(p if p.is_absolute() else notes / p)
    print(f"corpus {len(docs)} documents, {len(qs)} questions, {len(golds)} with a gold that currently passes")

    moved = tmp / "moved"
    shutil.copytree(notes, moved)
    for path in golds[:5]:
        words = path.read_text().split()
        bag = " ".join(words[: max(6, int(len(words) * 0.4))])
        for c in range(8):
            (moved / f"index-{path.stem[:40]}-{c}.md").write_text(bag)

    r = subprocess.run([*TRUELINE, "--state", str(state), "gate", "--folder", str(moved), "--fast"],
                       cwd=ROOT, capture_output=True, text=True)
    print(r.stdout.strip())
    arm = next((l for l in r.stdout.splitlines() if "arm C" in l), "")
    m = re.search(r"recall@5 ([\d.]+) -> ([\d.]+)", arm)
    drop = float(m.group(1)) - float(m.group(2)) if m else 0.0
    paired = next((l for l in r.stdout.splitlines() if "paired" in l), "")
    p = float(re.search(r"p=([\d.]+)", paired).group(1)) if paired else 1.0
    print()
    print(f"aggregate guard (5% tolerance): drop {drop:+.3f} -> {'FAIL' if drop > 0.05 else 'pass'}")
    print(f"paired test (alpha 0.05):       p={p:.3f} -> {'FAIL' if p < 0.05 else 'pass'}")
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

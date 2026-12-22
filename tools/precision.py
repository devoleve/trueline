"""The gate's operating characteristics: how often it fails a change that broke nothing,
and how small a regression it can see.

`docs/positioning.md` says the repo has no precision bench, and that the honest answer is no
figure rather than a figure without a script behind it. This is the script. It answers two
questions on corpora this repository rebuilds:

  - **False alarms.** Over a population of edits, how often does the gate exit 1 when no
    question went from pass to fail? Split by edit class, because the classes are not the
    same claim: a rename, a frontmatter edit and a re-wrap cannot change a ranking at all
    (any failure there is a defect in the gate, not a regression), while a new week of notes
    or an appended sentence is a real content change and can move a ranking honestly.
  - **Detection.** How many broken questions does it take before the gate fails? The README
    states the arithmetic (the paired test needs five one-way flips, the aggregate fires at
    5% of the scored set). This measures the arithmetic end to end, on a run.

The corpus is `tools/make_wide`, the same generator the README's figures come from, at a
different seed per replicate: same model of a corpus, independent draws. The regression is
the mechanism `tools/show_gap` already uses, a flood of short notes repeating a gold note's
own words, applied to m gold notes chosen at random from the questions that pass.

Nothing here is tuned to a result. Every condition is applied to the corpus and then measured;
the number of questions that actually broke is read from the run, never assumed from the
number of notes flooded.

    python -m tools.precision --replicates 20

Prints one row per condition and, with --json, writes the raw per-run records.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import shutil
import sys
import tempfile
import textwrap
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import make_wide                      # noqa: E402
from trueline_gate import regress                # noqa: E402

# Vocabulary for the new notes a benign import adds: words that appear in no generated
# question and in no generated note, so the only thing these documents change is the corpus
# they land in. That is what an import of a week of meeting notes on new projects looks like.
NEW_TOPICS = ["zephyr quill", "tundra kiln", "cobalt wharf", "saffron gate", "marl spire",
              "quill feint", "basalt ley", "tessera bight"]
NEW_FIELDS = ["onboarding checklist", "vendor shortlist", "rota draft", "budget note"]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval: correct at small n and at 0, where a plain proportion is not."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


# --------------------------------------------------------------------- edits
# Each edit takes the corpus folder and the original text of every file it may touch, and
# writes the changed corpus in place. `restore` puts the corpus back between conditions, so
# every condition is measured against the same baseline.

def read_all(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(folder.rglob("*")) if p.is_file()}


def restore(folder: Path, original: dict[str, str]) -> None:
    for p in folder.rglob("*"):
        if p.is_file() and p.relative_to(folder).as_posix() not in original:
            p.unlink()
    for rel, text in original.items():
        path = folder / rel
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")


def edit_rename(folder: Path, original: dict[str, str]) -> str:
    """Same bytes, new path. The content is untouched, so no ranking can move."""
    for rel in original:
        src, dst = folder / rel, folder / rel.replace(".md", " (renamed).md")
        if dst.exists():
            dst = folder / rel.replace(".md", f" (renamed {len(rel)}).md")
        src.rename(dst)
    return "every note renamed, content byte-identical"


def edit_frontmatter(folder: Path, original: dict[str, str]) -> str:
    """A tag added to the frontmatter. The body is what is indexed, and it does not change.

    The line goes in before the closing fence and every other byte stays where it was: a
    version of this that dropped the fence turned the frontmatter into body text, which is a
    different edit and one nobody makes.
    """
    for rel, text in original.items():
        lines = text.splitlines(keepends=True)
        if len(lines) < 3 or lines[0].strip() != "---":
            continue
        closing = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if closing is None:
            continue
        lines.insert(closing, "tags: synthetic, reviewed\n")
        (folder / rel).write_text("".join(lines), encoding="utf-8")
    return "tags added to frontmatter, body byte-identical"


def edit_rewrap(folder: Path, original: dict[str, str]) -> str:
    """Whitespace only: the body re-wrapped at 60 columns. Same words in the same order."""
    for rel, text in original.items():
        head, sep, body = text.partition("\n---\n")
        if not sep:
            continue
        wrapped = "\n\n".join("\n".join(textwrap.wrap(p, width=60)) if p.strip() else p
                              for p in body.split("\n\n"))
        (folder / rel).write_text(f"{head}{sep}{wrapped}", encoding="utf-8")
    return "body re-wrapped at 60 columns, same words"


def edit_new_notes(folder: Path, original: dict[str, str], docs: int, rng: random.Random) -> str:
    """A week of notes on projects no question asks about: the everyday re-import."""
    added = max(1, int(round(docs * 0.10)))
    for i in range(added):
        topic = NEW_TOPICS[i % len(NEW_TOPICS)]
        field = NEW_FIELDS[i % len(NEW_FIELDS)]
        body = (f"The {field} for the {topic} project is {20 + i % 900}. "
                f"We reviewed it with the team and nothing else changed. "
                f"Filed under {topic} notes for the quarter.")
        (folder / f"2026-{1 + i % 12:02d}-{1 + i % 28:02d} - {topic} {field} {i}.md").write_text(
            f"---\nsynthetic: true\nsubject: {topic}\n---\n\n{body}", encoding="utf-8")
    return f"{added} notes added on subjects no question asks about"


def edit_append(folder: Path, original: dict[str, str]) -> str:
    """One sentence appended to every note: content changed, no figure changed."""
    line = "\n\nFiled after review; the figures above did not change.\n"
    for rel, text in original.items():
        (folder / rel).write_text(text + line, encoding="utf-8")
    return "one sentence appended to every note, no figure touched"


def edit_expand(folder: Path, original: dict[str, str]) -> str:
    """A paragraph of ordinary prose added to every note: content changed, no figure changed."""
    filler = ("We also talked about the office move, the parking situation, and who is bringing "
              "what to the Friday lunch. Nothing in this paragraph changes any figure above. ")
    for rel, text in original.items():
        (folder / rel).write_text(text + "\n\n" + filler * 2, encoding="utf-8")
    return "two sentences of unrelated prose appended to every note"


def edit_flood(folder: Path, gold: list[Path], copies: int) -> str:
    """The regression show_gap uses: short notes repeating a gold note's own words."""
    for path in gold:
        words = path.read_text(encoding="utf-8").split()
        bag = " ".join(words[: max(6, int(len(words) * 0.4))])
        for c in range(copies):
            (folder / f"index-{path.stem[:40]}-{c}.md").write_text(bag, encoding="utf-8")
    return f"{len(gold)} gold notes flooded with {copies} near-duplicate notes each"


# ------------------------------------------------------------------- measuring

def measure(result: dict) -> dict:
    """Read the verdict and the raw flip counts out of one gate run."""
    now = result["now"]["C"]["per"]
    base = result["baseline"]["per_question"]
    broken = [qid for qid in now
              if base.get(qid, {}).get("pass") is True and now[qid].get("pass") is False]
    recovered = [qid for qid in now
                 if base.get(qid, {}).get("pass") is False and now[qid].get("pass") is True]
    failures = result["failures"]
    paired_only = bool(result["paired"]["C"]["regressed"]) and result["paired"]["C"]["p"] < 0.05
    aggregate_only = result["deltas"]["C"]["delta"] < -result["tolerance"]
    return {
        "failed": bool(result["failed"]),
        "paired_only": paired_only,
        "aggregate_only": aggregate_only,
        # the gate's own count, which leaves out a counting question whose movement the
        # added documents explain; `flips` is every pass-to-fail, for comparison
        "broken": result["paired"]["C"]["regressed"],
        "flips": len(broken),
        "recovered": len(recovered),
        "explained": len(result["explained_drift"]),
        "before": round(result["deltas"]["C"]["before"], 4),
        "after": round(result["deltas"]["C"]["after"], 4),
        "drop": round(result["deltas"]["C"]["delta"], 4),
        "p": result["paired"]["C"]["p"],
        "lost": any("lost their source document" in f for f in failures),
        "renamed": bool(result["rename_note"]),
        "reasons": failures,
    }


def run_condition(folder: Path, state: Path, original: dict[str, str], apply) -> dict:
    detail = apply()
    try:
        result = regress.gate(str(folder), state=state, full=False)
    finally:
        restore(folder, original)
    row = measure(result)
    row["edit"] = detail
    return row


def report(rows: dict[str, list[dict]], docs: int, replicates: int, seed_base: int) -> None:
    """Print the two tables.

    Reads the same records whether they were just measured or loaded from a committed
    --json file, so the numbers on the docs page can be re-derived without re-running.
    """
    print()
    print(f"gate operating characteristics: {replicates} corpora of {docs} notes, "
          f"seeds {seed_base}-{seed_base + replicates - 1}, k=5, lexical arm only")
    print()
    head = f"{'condition':<12} {'runs':>5} {'shipped':>8} {'paired':>7} {'aggregate':>10} " \
           f"{'rate':>7} {'95% interval':>15} {'broke':>7} {'flips':>6} {'drop':>7} {'p':>6}"
    print(head)
    print("-" * len(head))
    for name, group in rows.items():
        n = len(group)
        k = sum(1 for r in group if r["failed"])
        lo, hi = wilson(k, n)
        broke = sum(r["broken"] for r in group) / n
        flips = sum(r["flips"] for r in group) / n
        drops = sorted(r["drop"] for r in group)
        ps = sorted(r["p"] for r in group)
        paired = sum(1 for r in group if r["paired_only"])
        aggregate = sum(1 for r in group if r["aggregate_only"])
        print(f"{name:<12} {n:>5} {k:>8} {paired:>7} {aggregate:>10} "
              f"{k / n:>6.0%} {f'{lo:.1%}-{hi:.1%}':>15} {broke:>7.1f} {flips:>6.1f} "
              f"{drops[len(drops) // 2]:>7.3f} "
              f"{ps[len(ps) // 2]:>6.3f}")
    runs = {r["seed"]: r["before"] for group in rows.values() for r in group if "before" in r}
    if runs:
        values = sorted(runs.values())
        print()
        print(f"baseline recall@5 across the {len(values)} corpora: {values[0]:.3f} to "
              f"{values[-1]:.3f}, median {values[len(values) // 2]:.3f}")
    print()
    for name, group in rows.items():
        fired = [r for r in group if r["failed"]]
        if not fired:
            continue
        r = fired[0]
        print(f"{name}: first failure, seed {r['seed']}: {r['reasons'][0]}")
    print()
    print("shipped is the verdict `trueline gate` gives; paired and aggregate are each guard on")
    print("its own, which is what this would be with only one of them. broke is the questions")
    print("the gate counts as regressions and flips is every pass-to-fail question including a")
    print("count whose movement the added documents explain, so a failure with broke=0 is a")
    print("false alarm: nothing regressed and the gate still exited 1.")

    # The flood rows are named for how many notes were flooded, not for how many questions
    # broke, and one gold note carries more than one question. The measured count is the only
    # honest x-axis, so pool every flood run and bin it by what actually broke.
    floods = [r for name, group in rows.items() if name.startswith("flood-") for r in group]
    if not floods:
        return
    print()
    print("detection by the questions the gate counts as broken, every flood run pooled")
    print(f"{'broken questions':>17} {'runs':>5} {'shipped':>8} {'paired':>7} {'aggregate':>10} "
          f"{'rate':>7} {'95% interval':>15} {'median drop':>12}")
    edges = [(0, 0), (1, 4), (5, 9), (10, 19), (20, 39), (40, 10 ** 6)]
    for lo_b, hi_b in edges:
        group = [r for r in floods if lo_b <= r["broken"] <= hi_b]
        if not group:
            continue
        n = len(group)
        k = sum(1 for r in group if r["failed"])
        lo, hi = wilson(k, n)
        drops = sorted(r["drop"] for r in group)
        paired = sum(1 for r in group if r["paired_only"])
        aggregate = sum(1 for r in group if r["aggregate_only"])
        label = f"{lo_b}" if lo_b == hi_b else (f"{lo_b}-{hi_b}" if hi_b < 10 ** 6 else f"{lo_b}+")
        print(f"{label:>17} {n:>5} {k:>8} {paired:>7} {aggregate:>10} {k / n:>6.0%} "
              f"{f'{lo:.1%}-{hi:.1%}':>15} {drops[len(drops) // 2]:>12.3f}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replicates", type=int, default=20, help="independent corpora to measure on")
    ap.add_argument("--docs", type=int, default=4000, help="notes per corpus, the README's large corpus")
    ap.add_argument("--seed-base", type=int, default=1000, help="first seed; replicate i uses seed+i")
    ap.add_argument("--flood-sizes", default="1,2,4,8,16", help="gold notes flooded, per replicate")
    ap.add_argument("--flood-copies", type=int, default=8, help="near-duplicate notes per gold note")
    ap.add_argument("--json", dest="json_path", default="", help="write per-run records here")
    ap.add_argument("--keep", action="store_true", help="keep the last corpus for inspection")
    ap.add_argument("--append", action="store_true",
                    help="merge this run's records into an existing --json file, keyed by seed")
    ap.add_argument("--from-json", default="",
                    help="print the tables from a committed --json file instead of measuring")
    a = ap.parse_args()

    if a.from_json:
        saved = json.loads(Path(a.from_json).read_text(encoding="utf-8"))
        rows = saved["rows"]
        report(rows, saved.get("docs", a.docs), len(next(iter(rows.values()))), saved["seeds"][0])
        return 0

    flood_sizes = [int(x) for x in a.flood_sizes.split(",") if x.strip()]
    rows: dict[str, list[dict]] = {}
    started = time.time()
    tmp = Path(tempfile.mkdtemp(prefix="trueline-precision-"))
    try:
        for i in range(a.replicates):
            seed = a.seed_base + i
            notes = tmp / f"notes-{seed}"
            state = tmp / f"state-{seed}"
            make_wide.build(notes, a.docs, seed)
            regress.init(str(notes), state=state, force=True)
            original = read_all(notes)
            rng = random.Random(seed * 7919)

            # gold notes to flood: the sources of questions that pass at the baseline
            docs_by_id = {d["id"]: d for d in
                          (json.loads(l) for l in
                           (state / "corpus" / "documents.jsonl").read_text().splitlines() if l.strip())}
            questions = [json.loads(l) for l in
                         (state / "questions.jsonl").read_text().splitlines() if l.strip()]
            baseline = json.loads((state / "baseline.json").read_text())
            passing = [q for q in questions
                       if baseline["per_question"].get(q["id"], {}).get("pass") and q.get("sources")
                       and q["family"] != "counting"]
            gold_pool = []
            for q in passing:
                d = docs_by_id.get(q["sources"][0])
                if d:
                    p = Path(d["path"])
                    gold_pool.append(p if p.is_absolute() else notes / p)
            gold_pool = sorted(set(gold_pool))
            rng.shuffle(gold_pool)

            conditions = {
                "unchanged": lambda: run_condition(notes, state, original, lambda: "no edit"),
                "rename": lambda: run_condition(notes, state, original,
                                                lambda: edit_rename(notes, original)),
                "frontmatter": lambda: run_condition(notes, state, original,
                                                     lambda: edit_frontmatter(notes, original)),
                "rewrap": lambda: run_condition(notes, state, original,
                                                lambda: edit_rewrap(notes, original)),
                "new-notes": lambda: run_condition(notes, state, original,
                                                   lambda: edit_new_notes(notes, original, a.docs, rng)),
                "append": lambda: run_condition(notes, state, original,
                                                lambda: edit_append(notes, original)),
                "expand": lambda: run_condition(notes, state, original,
                                                lambda: edit_expand(notes, original)),
            }
            for m in flood_sizes:
                if m > len(gold_pool):
                    continue
                pick = gold_pool[:m]
                conditions[f"flood-{m}"] = (
                    lambda pick=pick, m=m: run_condition(
                        notes, state, original, lambda: edit_flood(notes, pick, a.flood_copies)))
            for name, fn in conditions.items():
                row = fn()
                row["seed"] = seed
                rows.setdefault(name, []).append(row)
            shutil.rmtree(notes, ignore_errors=True)
            shutil.rmtree(state, ignore_errors=True)
            print(f"  replicate {i + 1}/{a.replicates} (seed {seed}) done, "
                  f"{time.time() - started:.0f}s", file=sys.stderr)
        if a.keep:
            print(f"corpora under {tmp}", file=sys.stderr)
    finally:
        if not a.keep:
            shutil.rmtree(tmp, ignore_errors=True)

    report(rows, a.docs, a.replicates, a.seed_base)

    if a.json_path:
        out = Path(a.json_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        block = ("python -m tools.precision "
                 f"--replicates {a.replicates} --docs {a.docs} --seed-base {a.seed_base} "
                 f"--flood-sizes {a.flood_sizes} --flood-copies {a.flood_copies}")
        blocks = [block]
        if a.append and out.exists():
            # A 40-replicate run on one vCPU takes minutes, so it is measured in blocks. Each
            # block writes the same file and the records are merged by seed, which keeps the
            # raw file exactly what one run would have written.
            prior_doc = json.loads(out.read_text(encoding="utf-8"))
            prior = prior_doc["rows"]
            blocks = prior_doc.get("blocks", []) + [block]
            for name, group in rows.items():
                merged = {r["seed"]: r for r in prior.get(name, [])}
                merged.update({r["seed"]: r for r in group})
                rows[name] = [merged[s] for s in sorted(merged)]
            seeds = sorted({r["seed"] for group in rows.values() for r in group})
        else:
            seeds = list(range(a.seed_base, a.seed_base + a.replicates))
        # The command that reproduces the whole file in one go, whether or not it was run in
        # one go: the seeds are contiguous, so this is the same population.
        one_go = ("python -m tools.precision "
                  f"--replicates {len(seeds)} --docs {a.docs} --seed-base {seeds[0]} "
                  f"--flood-sizes {a.flood_sizes} --flood-copies {a.flood_copies}")
        out.write_text(json.dumps({"command": one_go, "blocks": blocks,
                                   "docs": a.docs, "seeds": seeds,
                                   "rows": rows}, indent=2) + "\n", encoding="utf-8")
        print(f"raw records: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

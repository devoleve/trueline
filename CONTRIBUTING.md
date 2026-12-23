# Contributing

Small repo, one rule that matters: **every claim in the README is a number from a run on
the machine described in `docs/benchmarks.md`.** If you change behaviour, re-measure the
numbers your change touches, or say in the pull request which claim is now stale. A change
that makes the tool more sophisticated without making it catch more real regressions is
not an improvement, and the project would rather hear that than have it shipped.

## Before you write code

- A wrong verdict (a regression the gate missed, or a good change it failed) has its own
  [issue form](https://github.com/phanindrasai27/trueline/issues/new/choose), and so does a
  claim in this README that does not reproduce on your machine. Those two are the failures
  this project exists to prevent, so they get asked about first.
- A security problem goes to a private advisory, never a public issue: [SECURITY.md](SECURITY.md).
- A question about using the tool belongs in
  [Discussions](https://github.com/phanindrasai27/trueline/discussions), so the issue tracker
  stays a list of defects.

## Running the tests

```bash
make test          # python -m unittest discover -s tests -p "test_*.py"
make acceptance    # runs every command block in README.md in a fresh virtualenv
```

`make test` needs nothing beyond the package itself. `make acceptance` needs a
network once, for the virtualenv it builds, and it is the job that keeps the README
honest: a stale command in it fails the build instead of misleading a reader.

The figures on the front page are checked too. `tests/test_readme_numbers.py` reads the
numbers `README.md` states, runs the commands that print them (`trueline init` and `gate` on
the demo corpus, `python -m tools.show_gap`, and the release wheel URL), and fails when the
two disagree. The page is the expectation in that test and the command is the fact, so when a
number moves the fix is the page or the code, never the assertion: relaxing the test turns off
the check that would have caught the figures this page shipped wrong, and the failure message
already quotes the sentence it read.

## Getting set up

```bash
git clone https://github.com/phanindrasai27/trueline && cd trueline
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"     # numpy, fastembed, pypdf: what the benchmarks used
make demo-gate              # the whole demo, three gates, no network
python -m unittest discover -s tests -p "test_*.py"
```

The fast path has no dependencies at all: `pip install .` and `make demo-gate` work on a
bare interpreter. numpy, fastembed and pypdf are optional and only widen what runs.

## What a pull request needs

- Tests pass, including on the oldest supported interpreter (3.10) and the newest (3.13).
  CI runs the matrix; do not merge red.
- A behaviour change comes with a test that would fail without it. The two bugs this repo
  found in its own history were both caught by an assertion that had been written for a
  different reason.
- If the change affects a number in the README, `docs/benchmarks.md`, `CHANGELOG.md`,
  `examples/README.md` or `fixtures/expected.json`, re-measure it on your machine and put
  the new value in the same commit. `tests/test_regress.py` asserts the expected fixture, so
  a stale one fails the build rather than drifting.
- If the change touches the question generator, regenerate `demo/transcript.txt` with a real
  run: it is quoted on the front page.
- No network in tests, no keys, no sleeps longer than a second.

## What gets rejected

The bar is the first paragraph of this file, and these are the ways a change fails it:

- **A dependency on the fast path.** `pip install trueline-gate` and `make demo-gate` work on a
  bare interpreter with nothing installed. A library goes behind an extra, and the pure path
  keeps working and stays tested against the fast one.
- **More sophistication without a regression caught.** A better ranker that does not change a
  verdict on a corpus where the gate is wrong today is not an improvement. Say which corpus,
  and what the gate says before and after.
- **A relaxed assertion.** If a number moved, the fix is the page or the code. A pull request
  that loosens a test to make it pass will be closed; the failure message already quotes the
  sentence it read.
- **A refactor with no behaviour behind it.** Moving code around is fine inside a change that
  fixes something. On its own it costs review time and cannot be verified.
- **A claim nobody can run.** "Faster", "more accurate", "production-ready", without a
  command that prints the number. This project's value is that its figures are checkable, so
  an unchecked figure is a defect.
- **A diff nobody can read in one sitting.** Small changes get merged; a large one waits for
  someone with an hour to spare, which is usually nobody.

## Good first issues

[`good first issue`](https://github.com/phanindrasai27/trueline/labels/good%20first%20issue) is
used for changes that are contained and have a test that can be written before the fix: a
tokenizer that mishandles a character, a file format that is skipped without a word, a flag
that does not exist yet. Each one names the file the change goes in and the command that
proves it worked.

Comment on the issue to claim it, so two people do not write the same patch. If you have not
opened a pull request before, say so in the comment: that gets you more guidance, not less
review.

## How a change is reviewed

One maintainer reads every pull request. Expect a reply within a few days, and expect the
first reply to be about the measurement rather than the style: which corpus, what the gate
said before, what it says after. A pull request that answers that up front usually takes one
round.

Merges are merge commits, never squash, so your commit stays yours. If a change is right but a
number is stale, you will be asked to re-measure rather than have it fixed for you: the person
who ran the command is the one who can say what it printed.

`contribution-guard` runs on pull requests from forks, and it is one of the required checks. It
posts one comment naming anything on the list above that the pull request is missing, and takes
that comment back once nothing is missing. Auto-merge is switched on for a pull request from a
fork when it is ready for review, so for an outside change a red check is the only thing between
it and `main`. A pull request from a branch inside this repository does not get auto-merge: it
merges by hand, after the same required checks pass.

A branch does not have to be up to date with `main` before it merges. That is deliberate: a
pull request from a fork cannot be updated from this side, so requiring it stalls every outside
contributor until its author happens to push again. The cost is merge skew: two pull requests can
each pass against slightly different bases, and the second merges onto a base it never ran
against. If that ever breaks `main`, re-run the checks against the new base and fix what they
find; do not turn the requirement back on, because that trades a rare breakage for a permanent
stall on the people the project is trying to attract.

## AI assistance

Writing a patch with a model is allowed and does not need to be declared. Two things are
required of it:

- **You ran the checks.** `make test` and `make acceptance` on your machine, not a claim that
  they would pass.
- **You can explain the diff.** If a reviewer asks why a line is there, "the model wrote it" is
  not an answer, and a change nobody can explain is a change nobody can maintain.

Do not paste a measurement you did not run. A number in a pull request is a claim about your
machine, and this repository is built on the idea that those are checkable.

## Where things are

| path | what lives there |
|---|---|
| `trueline_gate/regress.py` | the verbs, the gate's decision, the diagnosis |
| `trueline_gate/qgen.py` | question generation by rule, the sealed split, the family caps |
| `trueline_gate/bm25.py` | lexical scoring: pure Python, plus a numpy path that must agree with it |
| `trueline_gate/dense.py` | the optional embedding arms and the content-hash cache |
| `trueline_gate/extract.py` | what each file format turns into |
| `tools/make_wide.py`, `tools/show_gap.py` | the large synthetic corpus and the paired-test demonstration |
| `tools/ceiling.py`, `docs/ceiling.md` | how much of a recall number is the question set rather than the ranking |
| `tools/make_hard.py`, `tools/chunk_ablation.py` | the corpus where each answer is one note, and what three retrievers score on it |
| `docs/benchmarks.md` | where the time goes, measured |

## Style

Match the file you are in. Comments explain *why*, especially where a number or a
threshold was chosen, and name the measurement behind it. No dependency is added to the
fast path: if it needs one, it goes behind an extra and the pure path stays.

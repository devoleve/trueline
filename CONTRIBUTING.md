# Contributing

Small repo, one rule that matters: **every claim in the README is a number from a run on
the machine described in `docs/benchmarks.md`.** If you change behaviour, re-measure the
numbers your change touches, or say in the pull request which claim is now stale. A change
that makes the tool more sophisticated without making it catch more real regressions is
not an improvement, and the project would rather hear that than have it shipped.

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

## Where things are

| path | what lives there |
|---|---|
| `trueline_gate/regress.py` | the verbs, the gate's decision, the diagnosis |
| `trueline_gate/qgen.py` | question generation by rule, the sealed split, the family caps |
| `trueline_gate/bm25.py` | lexical scoring: pure Python, plus a numpy path that must agree with it |
| `trueline_gate/dense.py` | the optional embedding arms and the content-hash cache |
| `trueline_gate/extract.py` | what each file format turns into |
| `tools/make_wide.py`, `tools/show_gap.py` | the large synthetic corpus and the paired-test demonstration |
| `docs/benchmarks.md` | where the time goes, measured |

## Style

Match the file you are in. Comments explain *why*, especially where a number or a
threshold was chosen, and name the measurement behind it. No dependency is added to the
fast path: if it needs one, it goes behind an extra and the pure path stays.

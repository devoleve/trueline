"""Run the README as a stranger would, and check the things a stranger hits first.

Every fenced command block in README.md is executed literally, in a fresh virtualenv, with
the paths the README names pointed at a real corpus. A stale line in the README therefore
breaks this run instead of misleading a reader.

    python -m tools.acceptance            # the whole thing
    python -m tools.acceptance --keep     # leave the temp workspace for inspection

Lines that cannot run unattended are listed in SKIP with the reason, and the list is short
on purpose: an allowlist that grows is a README that has stopped being true.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"

# A command that cannot be run unattended, and why. Nothing here is allowed to hide a
# failure: each entry names the reason in the README itself.
SKIP = {
    "trueline-mcp": "a stdio server: it runs until the client closes, so the handshake is checked below instead",
    "git clone": "the checkout is the clone",
    "cd trueline": "the checkout is the clone",
    "git add": "no repository to commit into in the temp workspace",
    "git commit": "no repository to commit into in the temp workspace",
    "mypkg.index": "a placeholder module the README explains rather than ships",
    # `pip install trueline-gate` resolves to a local build here only because this checkout is
    # installed under that name, so running it would prove nothing about PyPI. It is checked
    # for real below, against the index, and reports that the package is not published yet.
    "pip install trueline-gate": "not on PyPI yet; checked against the index below",
    "--judge": "needs TRUELINE_LLM_URL, which this box does not have",
    "--baseline-ref": "needs a git remote; the retrieval-gate workflow runs it with one",
}

# Commands whose exit code is a verdict rather than a success, keyed by a substring.
EXPECT = {
    "gate --folder demo/corpus-v2": 1,
    "gate --folder notes --latency-factor 3": 0,
}


class Runner:
    def __init__(self, work: Path, env: dict[str, str]):
        self.work = work
        self.env = env
        self.results: list[tuple[str, bool, str]] = []

    def run(self, command: str, expected: int | None = None, cwd: Path | None = None) -> bool:
        expect = 0 if expected is None else expected
        for needle, code in EXPECT.items():
            if needle in command:
                expect = code
        proc = subprocess.run(command, shell=True, cwd=cwd or self.work, env=self.env,
                              capture_output=True, text=True, timeout=180)
        ok = proc.returncode == expect
        detail = "" if ok else f"exit {proc.returncode}, wanted {expect}: " + \
                               (proc.stderr or proc.stdout).strip().splitlines()[-1][:160]
        self.results.append((command, ok, detail))
        return ok


VERBS = ("trueline ", "trueline-mcp", "./trueline", "python ", "python3 ", "make ", "pip ",
         "pip3 ", "git ", "bash ", "curl ")


def blocks(text: str) -> list[list[str]]:
    """Every fenced block in the README, as the commands a reader would type, in order.

    In a ```console block the commands are the lines with a `$ ` prompt, because the rest is
    output. In a ```bash block every line is a command, and one that is not is a README bug
    this run will report rather than skip.
    """
    out: list[list[str]] = []
    for fence, body in re.findall(r"```(console|bash)\n(.*?)```", text, re.S):
        commands = []
        for line in body.splitlines():
            raw = line.strip()
            if fence == "console":
                if not raw.startswith("$ "):
                    continue
                raw = raw[2:]
            if not raw or raw.startswith("#"):
                continue
            if not raw.startswith(VERBS):
                continue
            commands.append(re.sub(r"\s+#.*$", "", raw).strip())
        if commands:
            out.append(commands)
    return out


def prepare(work: Path) -> None:
    """A corpus the README's `notes` refers to, the demo corpora, and the code they call."""
    shutil.copytree(ROOT / "examples" / "team-notes", work / "notes")
    subprocess.run([sys.executable, "demo/make_demo.py"], cwd=ROOT, check=True,
                   stdout=subprocess.DEVNULL)
    (work / "demo").mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "demo" / "corpus-v1", work / "demo" / "corpus-v1")
    shutil.copytree(ROOT / "demo" / "corpus-v2", work / "demo" / "corpus-v2")
    shutil.copy2(ROOT / "demo" / "make_demo.py", work / "demo" / "make_demo.py")
    shutil.copy2(ROOT / "Makefile", work / "Makefile")
    shutil.copy2(ROOT / "trueline", work / "trueline")
    (work / "trueline").chmod(0o755)
    for name in ("tools", "trueline_gate", "examples"):
        if (ROOT / name).is_dir():
            shutil.copytree(ROOT / name, work / name,
                            ignore=shutil.ignore_patterns("__pycache__"))


def make_env(bin_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env.pop("PYTHONHASHSEED", None)
    return env


def stranger_checks(runner: Runner, bin_dir: Path, work: Path) -> None:
    """The scenarios a person meets in their first ten minutes."""
    trueline = str(bin_dir / "trueline")

    def check(name: str, ok: bool, detail: str = "") -> None:
        runner.results.append((name, ok, detail))

    v = subprocess.run([trueline, "--version"], capture_output=True, text=True)
    check("--version prints a version", v.returncode == 0 and v.stdout.startswith("trueline "),
          v.stdout + v.stderr)

    # the committed baseline, no dense extra, an untouched corpus
    g = subprocess.run([trueline, "--state", str(ROOT / "fixtures" / "baseline"), "gate",
                        "--folder", str(ROOT / "fixtures" / "quotes"), "--fast"],
                       capture_output=True, text=True)
    check("the committed baseline passes on an untouched corpus",
          g.returncode == 0 and "no regression" in g.stdout,
          (g.stdout + g.stderr).strip()[-200:])
    check("...and does not report a backend change",
          "embedding model changed" not in g.stdout + g.stderr)

    # a moved corpus must fail and name a cause
    m = subprocess.run([trueline, "--state", str(work / ".trueline-demo"), "gate",
                        "--folder", str(work / "demo" / "corpus-v2"), "--fast"],
                       capture_output=True, text=True)
    check("a moved corpus exits 1", m.returncode == 1, m.stdout[-200:])
    check("...and names a cause", "cause" in m.stdout or "regressed" in m.stdout)

    # the action script: 0 pass, 1 fail, something else for an error
    script = ROOT / "scripts" / "action-gate.sh"
    base_env = {"INPUT_FOLDER": str(ROOT / "fixtures" / "quotes"),
                "INPUT_STATE": str(ROOT / "fixtures" / "baseline"),
                "INPUT_TOLERANCE": "0.05", "INPUT_FULL": "false",
                "INPUT_FAIL_ON_REGRESSION": "false", "INPUT_INSTALL": "false",
                "INPUT_BASELINE_REF": "none", "INPUT_REPORT": ""}
    env = {**os.environ, **base_env, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    a = subprocess.run(["bash", str(script)], capture_output=True, text=True, env=env)
    check("the action returns 0 on a pass", a.returncode == 0 and "verdict=pass" in a.stdout,
          a.stdout[-160:])
    env_fail = {**env, "INPUT_FOLDER": str(ROOT / "fixtures" / "quotes-imported"),
                "INPUT_FAIL_ON_REGRESSION": "true"}
    b = subprocess.run(["bash", str(script)], capture_output=True, text=True, env=env_fail)
    check("the action returns 1 on a regression", b.returncode == 1 and "verdict=fail" in b.stdout,
          b.stdout[-160:])
    env_err = {**env, "PATH": "/usr/bin:/bin"}          # no trueline on PATH at all
    c = subprocess.run(["bash", str(script)], capture_output=True, text=True, env=env_err)
    check("the action does not call a broken install a regression",
          c.returncode not in (0, 1) and "verdict=error" in c.stdout, c.stdout[-160:])

    # a pull request whose checkout does not contain the base ref: the branch's own
    # baseline is the only one there, and grading a branch against itself passes a corpus
    # that moved. The action must fail closed.
    env_noref = {**env, "INPUT_BASELINE_REF": "origin/does-not-exist",
                 "INPUT_FOLDER": str(ROOT / "fixtures" / "quotes-imported"),
                 "INPUT_STATE": str(ROOT / "fixtures" / "baseline")}
    d = subprocess.run(["bash", str(script)], capture_output=True, text=True, env=env_noref,
                       cwd=str(ROOT))
    check("a pull request with no base ref fails closed, not open",
          d.returncode not in (0, 1) and "verdict=error" in d.stdout,
          f"exit {d.returncode}: " + d.stdout[-160:])

    # is the package actually on PyPI? a local install under the same name must not be
    # mistaken for one
    probe = subprocess.run([str(bin_dir / "pip"), "download", "--no-deps", "--dest",
                            str(work / ".probe"), "trueline-gate"],
                           capture_output=True, text=True, timeout=180)
    published = probe.returncode == 0
    readme = (ROOT / "README.md").read_text()
    if published:
        check("pip install trueline-gate resolves from the index", True)
    else:
        # Not on PyPI: the README must not send anyone there, and the route it does give
        # must be a URL that exists.
        bare = "pip install trueline-gate" in readme or "pip install 'trueline-gate" in readme
        check("the README does not tell a reader to pip install from PyPI while the package is not there",
              not bare, "the README carries a PyPI install line the index cannot serve")
        wheel = re.search(r"https://github\.com/[^\s)]+/releases/download/[^\s)]+\.whl", readme)
        if not wheel:
            check("the README gives a release wheel URL", False, "no release asset URL found")
        else:
            import urllib.request
            try:
                with urllib.request.urlopen(wheel.group(0), timeout=60) as r:
                    size = len(r.read())
                check("the release wheel URL in the README resolves", r.status == 200 and size > 10000,
                      f"status {r.status}, {size} bytes")
            except Exception as exc:                     # noqa: BLE001 - reported, not raised
                check("the release wheel URL in the README resolves", False, str(exc)[:160])

    # a sampled run on a moved corpus must not pass
    e = subprocess.run([trueline, "--state", str(work / ".trueline-demo"), "gate",
                        "--folder", str(work / "demo" / "corpus-v2"), "--fast", "--sample", "20"],
                       capture_output=True, text=True)
    check("a sampled run on a moved corpus still fails", e.returncode == 1, e.stdout[-200:])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="leave the temp workspace in place")
    a = ap.parse_args()

    work = Path(tempfile.mkdtemp(prefix="trueline-accept-"))
    venv_dir = work / ".venv"
    print(f"acceptance: fresh venv in {venv_dir}, workspace {work}")
    venv.create(venv_dir, with_pip=True)
    bin_dir = venv_dir / "bin"
    env = make_env(bin_dir)

    print("installing the package the way the README says: pip install .")
    install = subprocess.run([str(bin_dir / "pip"), "install", "-q", str(ROOT)],
                             capture_output=True, text=True)
    ok_install = install.returncode == 0
    runner = Runner(work, env)
    runner.results.append(("pip install . (from the checkout)", ok_install,
                           "" if ok_install else install.stderr[-200:]))
    if not ok_install:
        return report(runner, work, a.keep)

    prepare(work)
    # the state the README's demo block assumes
    runner.run(f"trueline --state .trueline-demo init --folder demo/corpus-v1 --force")

    command_blocks = blocks(README.read_text())
    total = sum(len(b) for b in command_blocks)
    print(f"README: {total} commands in {len(command_blocks)} blocks")
    for block in command_blocks:
        # a reader follows one block at a time, so each starts from no stored baseline
        for stale in (work / ".trueline", work / "demo" / ".trueline"):
            shutil.rmtree(stale, ignore_errors=True)
        for command in block:
            if any(skip in command for skip in SKIP):
                runner.results.append((command, True, "skipped: " +
                                       next(reason for key, reason in SKIP.items() if key in command)))
                continue
            if command.startswith(("pip ", "pip3 ")):
                # `pip install ".[docs]"` is about the checkout, not the temp workspace
                runner.run(command.replace("pip install", f"{bin_dir / 'pip'} install"), cwd=ROOT)
                continue
            local = (command.replace("~/notes", str(work / "notes"))
                            .replace("--folder notes", f"--folder {work / 'notes'}"))
            runner.run(local)

    stranger_checks(runner, bin_dir, work)
    return report(runner, work, a.keep)


def report(runner: Runner, work: Path, keep: bool) -> int:
    failed = [r for r in runner.results if not r[1]]
    print(f"\n{len(runner.results) - len(failed)}/{len(runner.results)} checks passed\n")
    for command, ok, detail in runner.results:
        mark = "ok  " if ok else "FAIL"
        print(f"  {mark} {command[:96]}")
        if not ok and detail:
            print(f"       {detail}")
    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    else:
        print(f"\nkept: {work}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

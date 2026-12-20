"""Seeded-change study: make mutant commits, run thennow on each, score.

  python seed.py make APP          # one commit per mutant of APP, on top of its base
  python seed.py run APP [ID ...]  # thennow run for each mutant (skips ones already done)
  python seed.py score             # table of outcomes for every mutant run so far

Each app's "repo" in mutants.json is a local clone of it (checked out at "base" first).
Set THENNOW to the thennow to run, and SEED_OUT to write runs to another folder than out/.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MUTANTS = json.loads((HERE / "mutants.json").read_text())
APPS = MUTANTS["apps"]
OUT = HERE / os.environ.get("SEED_OUT", "out")
THENNOW = os.environ.get("THENNOW", "thennow")
NOBODY = ["-c", "user.name=seed", "-c", "user.email=seed@localhost"]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True,
                          text=True).stdout.strip()


def make(app: str) -> None:
    cfg = APPS[app]
    repo = Path(cfg["repo"]).expanduser()
    base = cfg["base"]
    for m in (m for m in MUTANTS["mutants"] if m["app"] == app):
        git(repo, "checkout", "-q", "--detach", base)
        path = repo / m["file"]
        text = path.read_text()
        if text.count(m["old"]) != 1:
            sys.exit(f"{m['id']}: 'old' found {text.count(m['old'])} times in {m['file']}")
        path.write_text(text.replace(m["old"], m["new"]))
        git(repo, "add", m["file"])
        git(repo, *NOBODY, "commit", "-q", "-m", f"{m['kind']}: {m['what']}")
        git(repo, "branch", "-f", f"seed/{m['id']}")
        print(m["id"], git(repo, "rev-parse", "--short", "HEAD"))
    git(repo, "checkout", "-q", "--detach", base)


def run(app: str, only: list[str]) -> None:
    cfg = APPS[app]
    repo = Path(cfg["repo"]).expanduser()
    OUT.mkdir(exist_ok=True)
    for m in (m for m in MUTANTS["mutants"] if m["app"] == app):
        if only and m["id"] not in only:
            continue
        report = OUT / f"{m['id']}.json"
        if report.exists():
            continue
        head = git(repo, "rev-parse", f"seed/{m['id']}")
        cmd = [THENNOW, "run", "--repo", str(repo), "--diff", f"{cfg['base']}..{head}",
               "--platform", "android", "--avd", "thennow", "--no-post", "--json", str(report),
               *cfg.get("args", [])]
        t0 = time.time()
        with (OUT / f"{m['id']}.log").open("w") as log:
            code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT,
                                  check=False).returncode
        took = round(time.time() - t0)
        # fail closed: a run counts only if its report exists
        ok = report.exists()
        print(f"{m['id']}\texit={code}\t{took}s\treport={'yes' if ok else 'NO'}", flush=True)
        (OUT / f"{m['id']}.meta").write_text(json.dumps({"exit": code, "seconds": took}))


def outcome(m: dict, rep: dict) -> tuple[str, str, list[str]]:
    targets = set(m["targets"])
    mine = [j for j in rep.get("journeys", []) if j["name"] in targets and j["kind"] != "control"]
    others = [f"{j['name']}={j['status']}" for j in rep.get("journeys", [])
              if j["name"] not in targets and j["status"] in ("changed", "unexpected change")]
    stats = [j["status"] for j in mine]
    if "changed" in stats:
        return "caught", ";".join(stats), others
    if "no visible change" in stats:
        return "missed", ";".join(stats), others
    if not mine:
        return "not picked", "", others
    return "not checked", ";".join(stats), others


def score() -> None:
    rows, tally = [], {}
    for m in MUTANTS["mutants"]:
        report = OUT / f"{m['id']}.json"
        if not report.exists():
            continue
        summary = json.loads(report.read_text())
        full = Path(summary["report"]).with_name("report.json")
        what, stats, others = outcome(m, json.loads(full.read_text()))
        info = OUT / f"{m['id']}.meta"
        meta = json.loads(info.read_text()) if info.exists() else {}
        rows.append([m["id"], m["app"], m["kind"], what, stats, ", ".join(others),
                     str(meta.get("seconds", ""))])
        tally[what] = tally.get(what, 0) + 1
    head = ["id", "app", "kind", "outcome", "target status", "other changed", "seconds"]
    name = "results.tsv" if OUT.name == "out" else f"results-{OUT.name}.tsv"
    (HERE / name).write_text("\n".join("\t".join(r) for r in [head, *rows]) + "\n")
    for r in rows:
        print("\t".join(r))
    print(tally)


if __name__ == "__main__":
    {"make": lambda: make(sys.argv[2]), "run": lambda: run(sys.argv[2], sys.argv[3:]),
     "score": score}[sys.argv[1]]()

"""Run the screen finder on the golden pull requests and score it.

    python eval/run.py [--cache FOLDER] [--only APP] [--json FILE] [--read]

Each app is cloned once into the cache (without file contents until they are needed).
Nothing is built or run: the finder only reads files. With --read, Claude reads each change
too (one call a pull request, on your Claude plan) and the two readings are scored together,
as a real run uses them.
"""

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

from journey_core.errors import JourneyError
from mobile_screen_graph import SetupError

from thennow import finder, gitio, plan
from thennow.report import Report
from thennow.run import MODEL

HERE = Path(__file__).parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, default=finder.HOME / "eval")
    parser.add_argument("--only", help="run one app (its key in golden.json)")
    parser.add_argument("--json", type=Path, help="write every result here")
    parser.add_argument("--read", action="store_true", help="Claude reads each change too")
    args = parser.parse_args()
    golden = json.loads((HERE / "golden.json").read_text(encoding="utf-8"))
    results = []
    for key, app in golden["apps"].items():
        if args.only and key != args.only:
            continue
        repo = _clone(args.cache, key, app["repo"])
        for case in app["cases"]:
            results.append({"app": key, **_run(repo, app, case, args.read)})
            print(_line(results[-1]), flush=True)
    _summary(results)
    if args.json:
        args.json.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 0


def _clone(cache: Path, key: str, repo: str) -> Path:
    dest = cache / key
    if not (dest / ".git").exists():
        cache.mkdir(parents=True, exist_ok=True)
        gitio.run("git", "clone", "--quiet", "--filter=blob:none", "--no-tags", "--single-branch",
                  f"https://github.com/{repo}.git", str(dest), cwd=cache)
    return dest


def _read(repo: Path, report: Report) -> dict:
    """The second reading, merged into `report`; what Claude itself said."""
    if not finder.worth_reading(report):
        return {"claude": None}
    with tempfile.TemporaryDirectory(prefix="thennow-eval-") as folder:
        gitio.write_commit(repo, report.head, Path(folder))
        reading = plan.read(plan.CodeLLM(MODEL, Path(folder)), report, repo)
    said = [{"name": s.name, "why": s.why, "taps": [t["words"] for t in s.route],
             "needs_account": s.scope == "sign_in"} for s in reading.screens]
    plan.merge(report, reading, finder.CAP)
    return {"claude": {"visible": reading.visible, "screens": said}}


def _run(repo: Path, app: dict, case: dict, read: bool = False) -> dict:
    started = time.monotonic()
    out = {"pr": case["pr"], "kind": case["kind"], "truth": case.get("truth", []),
           "visible": case["visible"]}
    try:
        base, head, title = gitio.pull_request(repo, case["pr"])
        report = finder.find_in_repo(repo, base, head, app["platform"], app["framework"])
        if read:
            out |= _read(repo, report)
    except (SetupError, JourneyError) as err:
        return {**out, "error": str(err)}
    picks = [p.name for p in report.picks]
    everything = picks + [p.name for p in report.others]
    truth = set(case.get("truth", []))
    out |= {"title": title, "class": report.pr_class.value, "picks": picks,
            "candidates": len(everything), "shell": bool(report.shell),
            "seconds": round(time.monotonic() - started, 1)}
    if not case["visible"]:
        out["verdict"] = "quiet" if not everything and not report.shell else "false alarm"
    elif "shell" in truth:
        out["verdict"] = "found" if report.shell or everything else "missed"
    elif "no_source" in truth and report.pr_class.value == "no_source":
        out["verdict"] = "flagged"
    elif not truth:
        out["verdict"] = "unscored"
    elif truth & set(picks):
        out["verdict"] = "found"
    elif truth & set(everything):
        out["verdict"] = "found past the cap"
    else:
        out["verdict"] = "missed"
    out["truth_in_picks"] = sorted(truth & set(picks))
    named = truth - {"shell", "no_source"}
    if case["visible"] and named:
        out["recall"] = round(len(named & set(picks)) / len(named), 2)
    return out


def _line(r: dict) -> str:
    if "error" in r:
        return f"{r['app']:12} #{r['pr']:<6} ERROR {r['error'][:90]}"
    return (f"{r['app']:12} #{r['pr']:<6} {r['kind']:10} {r['verdict']:18} {r['class']:9} "
            f"{r['candidates']:3} cand  {r['seconds']:5.1f}s  {', '.join(r['picks'])[:70]}")


def _summary(results: list[dict]) -> None:
    done = [r for r in results if "error" not in r]
    counts: dict[str, int] = {}
    for r in done:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    print()
    for verdict, n in sorted(counts.items()):
        print(f"{verdict:20} {n}")
    if done:
        print(f"{'most picks':20} {max(len(r['picks']) for r in done)}")
        print(f"{'slowest':20} {max(r['seconds'] for r in done)} s")
        recalls = [r["recall"] for r in done if "recall" in r]
        if recalls:
            print(f"{'mean recall':20} {sum(recalls) / len(recalls):.2f} over {len(recalls)}")
    if len(done) != len(results):
        print(f"{'errors':20} {len(results) - len(done)}")


if __name__ == "__main__":
    sys.exit(main())

"""The `thennow` command. For now it has one job: `thennow screens`, which names the
screens a pull request or a diff may change."""

import argparse
import json
import sys
from pathlib import Path

from mobile_screen_graph import SetupError

from thennow import __version__, finder, gitio
from thennow.report import render


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="thennow",
        description="Before and after videos of the mobile screens a pull request changes.")
    parser.add_argument("--version", action="version", version=f"thennow {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    screens = commands.add_parser(
        "screens", help="name the screens a pull request or a diff may change",
        description="Read a diff and name the screens that run the changed code, ranked, "
                    "each with the chain of code that leads there. Reads files only.")
    what = screens.add_mutually_exclusive_group(required=True)
    what.add_argument("--pr", type=int, metavar="NUMBER",
                      help="a pull request of this repository on GitHub (needs gh)")
    what.add_argument("--diff", metavar="BASE..HEAD", help="two commits of this repository")
    screens.add_argument("--repo", type=Path, default=Path(),
                         help="the app's repository (default: the current folder)")
    screens.add_argument("--platform", choices=["android", "ios"],
                         help="default: the one the folder has an app for")
    screens.add_argument("--framework",
                         help="native, native-compose, native-views, swiftui, uikit or "
                              "react-native (default: read from the folder)")
    screens.add_argument("--subdir", default="", help="where the app sits in the repository")
    screens.add_argument("--json", type=Path, metavar="FILE", help="also write the report here")
    screens.add_argument("--all", action="store_true",
                         help="list every candidate, not only the top few")
    args = parser.parse_args(argv)
    try:
        return _screens(args)
    except SetupError as err:
        print(f"thennow: {err}", file=sys.stderr)
        return 2


def _screens(args: argparse.Namespace) -> int:
    repo: Path = args.repo.resolve()
    title = ""
    if args.pr is not None:
        base, head, title = gitio.pull_request(repo, args.pr)
    else:
        base, dots, head = args.diff.partition("..")
        if not dots or not base or not head or head.startswith("."):
            raise SetupError(f"{args.diff!r} is not two commits: give them as BASE..HEAD")
    report = finder.find_in_repo(repo, base, head, args.platform or "", args.framework or "",
                                 args.subdir)
    if title:
        print(f"#{args.pr}: {title}")
    print(render(report, args.all))
    if args.json is not None:
        args.json.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    return 0

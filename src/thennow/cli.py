"""The `thennow` command.

- `thennow screens` names the screens a pull request or a diff may change.
- `thennow run` records them before and after, and posts one PR comment.
- `thennow doctor` says what the machine still needs.
- `thennow clean` removes what thennow keeps in ~/.thennow.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from mobile_screen_graph import SetupError

from thennow import __version__, finder, gitio, publish
from thennow.build.gradle import java_home
from thennow.device.android import avds, sdk_root, tool
from thennow.reach import Step
from thennow.report import render
from thennow.run import Recorder, remove_media
from thennow.workspace import Workspace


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

    run = commands.add_parser(
        "run", help="record the changed screens before and after, and post them on the PR",
        description="Find the screens, build both versions, record each screen on a headless "
                    "device, then post one comment on the pull request (or write a local page).")
    what = run.add_mutually_exclusive_group(required=True)
    what.add_argument("--pr", type=int, metavar="NUMBER", help="a pull request (needs gh)")
    what.add_argument("--diff", metavar="BASE..HEAD", help="two commits of this repository")
    run.add_argument("--repo", type=Path, default=Path(), help="the app's repository")
    run.add_argument("--platform", choices=["android", "ios"])
    run.add_argument("--framework")
    run.add_argument("--subdir", default="")
    run.add_argument("--avd", default="", help="the emulator to use (default: the first one)")
    run.add_argument("--setup", default="", metavar="COMMAND",
                     help="the project's own command that prepares a fresh copy for "
                          "building, run in thennow's copy (for example scripts/setup ci)")
    run.add_argument("--build-arg", action="append", default=[], metavar="ARG",
                     help="one more argument for the build tool (flutter build, Gradle or "
                          "xcodebuild); repeat for more. Give it as --build-arg=ARG, for "
                          "example --build-arg=--dart-define=LICHESS_HOST=lichess.org")
    run.add_argument("--no-noise-check", action="store_true",
                     help="record the base build once, not twice (faster; a clock or a live "
                          "feed then counts as a change)")
    run.add_argument("--controls", type=int, default=2, metavar="N",
                     help="also replay N screens the change should not touch, as an alarm "
                          "(only screens with a saved path; 0 turns it off)")
    run.add_argument("--no-post", action="store_true",
                     help="write a local page instead of posting")
    run.add_argument("--comment-on", metavar="OWNER/REPO#N",
                     help="post on this pull request instead of the one recorded")
    run.add_argument("--keep", action="store_true",
                     help="keep the local videos after a confirmed upload")

    path = commands.add_parser(
        "path", help="show the saved paths to screens, or save one by hand",
        description="Paths are found by the explorer and saved per app and screen. Save one "
                    "by hand when a screen needs a deep link, or to fix a path.")
    path.add_argument("--repo", type=Path, default=Path())
    path.add_argument("--app", help="the app's package or bundle id")
    path.add_argument("--screen", help="the screen's name, as `thennow screens` shows it")
    path.add_argument("--open", metavar="URL", help="first open this deep link")
    path.add_argument("--tap", action="append", default=[], metavar="LABEL",
                      help="then tap the element with this label (repeat for more steps)")
    path.add_argument("--steps", metavar="LIST",
                      help='steps in order, comma-separated: "tap:Next,open:app://saved,back"')
    path.add_argument("--start", action="store_true",
                      help="the screen is the one the app opens on: no steps")
    path.add_argument("--forget", action="store_true", help="remove the saved path")

    commands.add_parser("doctor", help="check the tools a run needs")
    clean = commands.add_parser("clean", help="remove what thennow keeps in ~/.thennow")
    clean.add_argument("--days", type=int, default=7,
                       help="remove runs older than this (default 7)")
    clean.add_argument("--all", action="store_true",
                       help="also remove copies of repositories, builds and saved paths")
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            return _run(args)
        if args.command == "doctor":
            return _doctor()
        if args.command == "path":
            return _path(args)
        if args.command == "clean":
            return _clean(args.days, args.all)
        return _screens(args)
    except SetupError as err:
        print(f"thennow: {err}", file=sys.stderr)
        return 2


def _commits(args: argparse.Namespace, repo: Path) -> tuple[str, str, str]:
    if args.pr is not None:
        return gitio.pull_request(repo, args.pr)
    base, dots, head = args.diff.partition("..")
    if not dots or not base or not head or head.startswith("."):
        raise SetupError(f"{args.diff!r} is not two commits: give them as BASE..HEAD")
    return base, head, ""


def _screens(args: argparse.Namespace) -> int:
    repo: Path = args.repo.resolve()
    base, head, title = _commits(args, repo)
    report = finder.find_in_repo(repo, base, head, args.platform or "", args.framework or "",
                                 args.subdir)
    if title:
        print(f"#{args.pr}: {title}")
    print(render(report, args.all))
    if args.json is not None:
        args.json.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    return 0


def _run(args: argparse.Namespace) -> int:
    repo: Path = args.repo.resolve()
    base, head, title = _commits(args, repo)
    target = _target(args, repo)
    if target is None and not args.no_post:
        print("thennow: no pull request to post on: writing a local page "
              "(give --pr or --comment-on to post)")
    recorder = Recorder(finder.HOME, repo, avd=args.avd, setup=args.setup,
                        noise=not args.no_noise_check, controls=args.controls,
                        build_args=args.build_arg)
    run, folder = recorder.record(base, head, args.platform or "", args.framework or "",
                                  args.subdir, args.pr, title)
    data = run.to_dict()
    for j in run.journeys:
        tag = " [control]" if j.kind == "control" else ""
        print(f"  {j.name}{tag}: {j.status}" + (f" ({j.detail})" if j.detail else ""))
    if target is None or args.no_post:
        page = publish.page(data, folder)
        print(f"report: {page}")
        return 0
    name, pr = target
    places = publish.upload(data, folder, name, finder.HOME / "upload")
    url = publish.comment(data, places, name, pr)
    shutil.rmtree(finder.HOME / "upload", ignore_errors=True)
    print(f"posted: {url}")
    if not args.keep:
        remove_media(folder)                # the upload is confirmed (R27)
        print(f"local videos removed; the report stays in {folder}")
    return 0


def _target(args: argparse.Namespace, repo: Path) -> tuple[str, int] | None:
    if args.no_post:
        return None
    if args.comment_on:
        m = re.fullmatch(r"([\w.-]+/[\w.-]+)#(\d+)", args.comment_on)
        if m is None:
            raise SetupError("--comment-on wants OWNER/REPO#NUMBER")
        return m.group(1), int(m.group(2))
    if args.pr is not None:
        return publish.repo_name(repo), args.pr
    return None


def _doctor() -> int:
    def check(name: str, ok: bool, fix: str) -> bool:
        print(f"  {'ok  ' if ok else 'MISSING'} {name}" + ("" if ok else f": {fix}"))
        return ok

    print("thennow doctor")
    good = [check("git", shutil.which("git") is not None, "install git")]
    gh = shutil.which("gh") or str(Path.home() / ".local/bin/gh")
    authed = Path(gh).exists() and subprocess.run(
        [gh, "auth", "status"], capture_output=True, check=False).returncode == 0
    good.append(check("GitHub CLI, signed in", authed, "install gh, then gh auth login"))
    good.append(check("ffmpeg", shutil.which("ffmpeg") is not None, "brew install ffmpeg"))
    signed_in = False
    if shutil.which("claude"):
        status = subprocess.run(["claude", "auth", "status"], capture_output=True, text=True,
                                check=False).stdout
        signed_in = '"loggedIn": true' in status
    good.append(check("Claude Code, signed in (finds paths no run saved)", signed_in,
                      "install Claude Code, then run `claude auth login`; runs whose paths "
                      "are saved work without it"))
    print("Android")
    sdk = sdk_root()
    good.append(check("Android SDK", sdk is not None, "install it, or set ANDROID_HOME"))
    if sdk is not None:
        good.append(check("adb", tool("adb") is not None, "sdkmanager platform-tools"))
        good.append(check("emulator", tool("emulator") is not None, "sdkmanager emulator"))
        good.append(check("an emulator image (AVD)", bool(avds()),
                          "create one: avdmanager create avd ..."))
    good.append(check("Java 17 or newer", bool(java_home()), "install a JDK 17"))
    print("iOS (optional)")
    xcode_ok = shutil.which("xcrun") is not None and subprocess.run(
        ["xcrun", "simctl", "help"], capture_output=True, check=False).returncode == 0
    check("Xcode and simctl", xcode_ok, "install Xcode, then xcode-select -s")
    if xcode_ok:
        runtimes = subprocess.run(["xcrun", "simctl", "list", "runtimes", "available"],
                                  capture_output=True, text=True, check=False).stdout
        check("an iOS simulator runtime", "iOS" in runtimes, "add one in Xcode > Components")
    return 0 if all(good) else 1


def _path(args: argparse.Namespace) -> int:
    ws = Workspace(finder.HOME, args.repo.resolve())
    saved = ws.saved_paths()
    sign_in = ws.needs_sign_in()
    if not (args.app and args.screen):
        if not saved and not sign_in:
            print("no saved paths for this repository")
        for app in sorted(saved.keys() | sign_in.keys()):
            print(app)
            for screen, steps in saved.get(app, {}).items():
                print(f"  {screen}: " + (" -> ".join(Step.from_dict(s).says() for s in steps)
                                          or "app start"))
            for screen, why in sign_in.get(app, {}).items():
                print(f"  {screen}: needs sign-in ({why})")
        return 0
    if args.forget:
        ws.forget_path(args.app, args.screen)
        print(f"forgot the path to {args.screen}")
        return 0
    steps = ([Step("open", url=args.open)] if args.open else []) + [
        Step("tap", label) for label in args.tap]
    for item in (args.steps or "").split(","):
        action, _, value = item.strip().partition(":")
        if not action:
            continue
        if action == "tap" and value:
            steps.append(Step("tap", value))
        elif action == "open" and value:
            steps.append(Step("open", url=value))
        elif action in ("back", "scroll") and not value:
            steps.append(Step(action))
        else:
            raise SetupError(f"not a step: {item!r} (tap:LABEL, open:URL, back or scroll)")
    if not steps and not args.start:
        raise SetupError("give --steps, --open URL, --tap LABEL or --start")
    ws.save_path(args.app, args.screen, [s.to_dict() for s in steps])
    print(f"saved: {args.screen}: " + (" -> ".join(s.says() for s in steps) or "app start"))
    return 0


def _clean(days: int, everything: bool) -> int:
    home = finder.HOME
    cutoff = time.time() - days * 86400
    removed = 0
    runs = home / "runs"
    for folder in sorted(runs.iterdir()) if runs.is_dir() else []:
        if everything or folder.stat().st_mtime < cutoff:
            shutil.rmtree(folder, ignore_errors=True)
            removed += 1
    shutil.rmtree(home / "upload", ignore_errors=True)
    if everything:
        for name in ("work", "cache"):
            shutil.rmtree(home / name, ignore_errors=True)
    print(f"removed {removed} runs" + (", copies, builds and saved paths" if everything else ""))
    return 0

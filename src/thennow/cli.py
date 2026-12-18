"""The `thennow` command.

- `thennow screens` names the screens a pull request or a diff may change.
- `thennow run` records them before and after, and posts one PR comment.
- `thennow verify` does the same for the work in a checkout, committed or not (for agents).
- `thennow mcp` serves verify to a coding agent as background jobs (MCP over stdio).
- `thennow doctor` says what the machine still needs.
- `thennow clean` removes what thennow keeps in ~/.thennow.
"""

import argparse
import json
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from journey_core.errors import JourneyError
from mobile_screen_graph import SetupError

from thennow import __version__, agent, apps, finder, gitio, publish
from thennow import setup as machine
from thennow.build.gradle import java_home
from thennow.device.android import avds, sdk_root, tool
from thennow.reach import Step
from thennow.report import render
from thennow.run import (
    CONTROL,
    CONTROLS,
    UNEXPECTED,
    UNVERIFIED,
    Recorder,
    Run,
    outcome,
    remove_media,
)
from thennow.workspace import Workspace


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _command(args)
    except (SetupError, JourneyError) as err:
        print(f"thennow: {err}", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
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
    _record_options(run)
    run.add_argument("--comment-on", metavar="OWNER/REPO#N",
                     help="post on this pull request instead of the one recorded")
    run.add_argument("--keep", action="store_true",
                     help="keep the local videos after a confirmed upload")
    run.add_argument("--json", type=Path, metavar="FILE",
                     help="also write a summary here (for CI)")
    run.add_argument("--fail-on-alarm", action="store_true",
                     help="exit with 3 when a screen the change should not touch changed")
    run.add_argument("--trust-pr", action="store_true",
                     help="build a pull request from a fork anyway: its build scripts run on "
                          "this machine, as you")

    _agent_commands(commands)

    path = commands.add_parser(
        "path", help="show the saved paths to screens, or save one by hand",
        description="Paths are found by the explorer and saved per app and screen. Save one "
                    "by hand when a screen needs a deep link, or to fix a path.")
    path.add_argument("--repo", type=Path, default=Path())
    path.add_argument("--platform", choices=["android", "ios"], default="android",
                      help="whose paths (default android)")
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
    setup = commands.add_parser("setup", help="install what an Android run needs (Mac or "
                                              "Linux): shows the plan, asks first")
    setup.add_argument("--yes", action="store_true", help="do not ask (CI)")
    setup.add_argument("--dry-run", action="store_true", help="only show the plan")
    clean = commands.add_parser("clean", help="remove what thennow keeps in ~/.thennow")
    clean.add_argument("--days", type=int, default=7,
                       help="remove runs older than this (default 7)")
    clean.add_argument("--all", action="store_true",
                       help="also remove copies of repositories, builds and saved paths")
    return parser


def _agent_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """verify, start, status, hook, prepare, watch and mcp: thennow for agents (V3)."""
    verify = commands.add_parser(
        "verify", help="record the work in this checkout, committed or not, before and after",
        description="For a coding agent or a developer: compare the checkout as it is "
                    "(uncommitted and new files too) with where the branch left the default "
                    "branch. Posts on the branch's open pull request, or writes a local page. "
                    "Exit code: 0 done, 3 unexpected change, 4 could not verify, 2 error.")
    _verify_options(verify)
    verify.add_argument("--json", type=Path, metavar="FILE",
                        help="also write a summary here, for an agent to read")
    start = commands.add_parser(
        "start", help="start `verify` in the background and return at once",
        description="Start `thennow verify` as a job; `thennow status` says how it is doing. "
                    "One job runs at a time.")
    _verify_options(start)
    for name, words in (("prepare", "build where the branch left the default branch, ahead "
                                    "of time, so the next verify builds only the change"),
                        ("watch", "keep doing `prepare` as the branch moves, until stopped")):
        cmd = commands.add_parser(name, help=words)
        cmd.add_argument("--repo", type=Path, default=Path(), help="the app's repository")
        cmd.add_argument("--base", default="", metavar="BRANCH")
        for flag in ("--platform", "--framework"):
            cmd.add_argument(flag, default="")
        cmd.add_argument("--subdir", default="")
        cmd.add_argument("--setup", default="", metavar="COMMAND")
        cmd.add_argument("--build-arg", action="append", default=[], metavar="ARG")
        for flag in ("--module", "--variant", "--scheme"):
            cmd.add_argument(flag, default="", metavar="NAME")
        if name == "watch":
            cmd.add_argument("--every", type=int, default=60, metavar="SECONDS",
                             help="how often to look at the branch (default 60)")
    status = commands.add_parser("status", help="how a background job is doing")
    status.add_argument("job", nargs="?", default="", help="the job id (default: the latest)")
    hook = commands.add_parser(
        "hook", help="start `verify` on every git push, in the background",
        description="Install a pre-push hook that starts `thennow verify --committed` as a "
                    "background job with these options. It never blocks or fails the push.")
    hook.add_argument("action", choices=["install", "remove"])
    _verify_options(hook)
    mcp = commands.add_parser(
        "mcp", help="serve verify_start and verify_status to a coding agent (MCP over stdio)",
        description="The agent can start a recording of this one checkout. The setup command "
                    "and build arguments are set here, never by the agent.")
    mcp.add_argument("--repo", type=Path, default=Path(), help="the app's repository "
                     "(default: this folder)")
    mcp.add_argument("--setup", default="", metavar="COMMAND")
    mcp.add_argument("--build-arg", action="append", default=[], metavar="ARG")


def _command(args: argparse.Namespace) -> int:
    if args.command == "run":
        return _run(args)
    if args.command == "verify":
        return _verify(args)
    if args.command == "start":
        job = agent.Jobs(finder.HOME).start(args.repo.resolve(), _verify_argv(args))
        print(f"started job {job}: `thennow status {job}` says how it is doing")
        return 0
    if args.command == "status":
        print(json.dumps(agent.Jobs(finder.HOME).status(args.job), indent=2))
        return 0
    if args.command == "hook":
        return _hook(args)
    if args.command in ("prepare", "watch"):
        return _watch(args, forever=args.command == "watch")
    if args.command == "mcp":
        fixed = agent.options(setup=args.setup, build_args=args.build_arg)
        agent.serve(agent.Server(agent.Jobs(finder.HOME), args.repo, fixed))
        return 0
    if args.command == "doctor":
        return _doctor()
    if args.command == "setup":
        return machine.main(yes=args.yes, dry_run=args.dry_run)
    if args.command == "path":
        return _path(args)
    if args.command == "clean":
        return _clean(args.days, args.all)
    return _screens(args)


def _verify_options(cmd: argparse.ArgumentParser) -> None:
    """The options of `verify`, also taken by `start` and `hook`."""
    cmd.add_argument("--base", default="", metavar="BRANCH",
                     help="compare with where the branch left this one (default: the "
                          "remote's default branch)")
    _record_options(cmd)
    cmd.add_argument("--committed", action="store_true",
                     help="record the last commit only, not uncommitted work")
    cmd.add_argument("--keep", action="store_true",
                     help="keep the local videos after a confirmed upload")


def _verify_argv(args: argparse.Namespace) -> list[str]:
    """`args` back as `thennow verify` options, without --repo."""
    out = agent.options(args.platform or "", args.base, args.setup, args.build_arg,
                        not args.no_post, args.committed)
    out += ["--framework", args.framework] if args.framework else []
    out += ["--subdir", args.subdir] if args.subdir else []
    out += ["--avd", args.avd] if args.avd else []
    for flag in ("module", "variant", "scheme"):
        out += [f"--{flag}", getattr(args, flag)] if getattr(args, flag) else []
    out += ["--no-noise-check"] if args.no_noise_check else []
    out += [f"--controls={args.controls}"] if args.controls != CONTROLS else []
    out += ["--keep"] if args.keep else []
    for flag, apk in (("--base-apk", args.base_apk), ("--head-apk", args.head_apk)):
        out += [flag, str(apk.resolve())] if apk is not None else []
    return out


def _record_options(cmd: argparse.ArgumentParser) -> None:
    """The options `run` and `verify` share."""
    cmd.add_argument("--repo", type=Path, default=Path(), help="the app's repository")
    cmd.add_argument("--platform", choices=["android", "ios"])
    cmd.add_argument("--framework")
    cmd.add_argument("--subdir", default="")
    cmd.add_argument("--avd", default="", help="the emulator (AVD) to start; thennow runs its "
                     "own copy and changes nothing in it (default: `thennow`, else the first)")
    cmd.add_argument("--setup", default="", metavar="COMMAND",
                     help="the project's own command that prepares a fresh copy for "
                          "building, run in thennow's copy (for example scripts/setup ci)")
    cmd.add_argument("--build-arg", action="append", default=[], metavar="ARG",
                     help="one more argument for the build tool (flutter build, Gradle or "
                          "xcodebuild); repeat for more. Give it as --build-arg=ARG, for "
                          "example --build-arg=--dart-define=LICHESS_HOST=lichess.org")
    cmd.add_argument("--module", default="", metavar="NAME",
                     help="Android: the app's Gradle module, such as :app (default: guessed)")
    cmd.add_argument("--variant", default="", metavar="NAME",
                     help="Android: the Gradle variant to build, such as prodDebug; Flutter: "
                          "the flavor (default: a demo flavor, else the default one)")
    cmd.add_argument("--scheme", default="", metavar="NAME",
                     help="iOS: the Xcode scheme; Flutter: the flavor (default: guessed)")
    cmd.add_argument("--no-noise-check", action="store_true",
                     help="record the base build once, not twice (faster; a clock or a live "
                          "feed then counts as a change)")
    cmd.add_argument("--controls", type=int, default=2, metavar="N",
                     help="also replay N screens the change should not touch, as an alarm "
                          "(only screens with a saved path; 0 turns it off)")
    cmd.add_argument("--no-post", action="store_true",
                     help="write a local page instead of posting")
    cmd.add_argument("--base-apk", type=Path, metavar="FILE",
                     help="Android: the base app, already built (with --head-apk): "
                          "nothing is built, so no JDK or build setup is needed")
    cmd.add_argument("--head-apk", type=Path, metavar="FILE",
                     help="Android: the changed app, already built (with --base-apk)")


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
    _refuse_strangers(args, repo)
    base, head, title = _commits(args, repo)
    target = _target(args, repo)
    if target is None and not args.no_post:
        print("thennow: no pull request to post on: writing a local page "
              "(give --pr or --comment-on to post)")
    run, where = _record(args, repo, base, head, title, args.pr, target)
    result = outcome(run)
    print(f"result: {result}")
    _summary(args.json, run, result, args.pr, where, posted=target is not None
             and not args.no_post)
    return 3 if args.fail_on_alarm and result == UNEXPECTED else 0


def _refuse_strangers(args: argparse.Namespace, repo: Path) -> None:
    """Building runs the pull request's own build scripts here, with this user's files and
    keys: not for a stranger's fork unless asked. Given APKs, nothing of it is built."""
    if args.pr is None or args.trust_pr or args.base_apk is not None:
        return
    if gitio.from_fork(repo, args.pr):
        raise SetupError(f"pull request #{args.pr} comes from a fork, and building it runs its "
                         "code on this machine. Read it first, then give --trust-pr, or give "
                         "--base-apk and --head-apk")


def _verify(args: argparse.Namespace) -> int:
    repo: Path = args.repo.resolve()
    base = gitio.fork_point(repo, args.base)
    head = gitio.resolve(repo, "HEAD") if args.committed else gitio.snapshot(repo)
    pr = None if args.no_post else gitio.branch_pull_request(repo)
    target = (publish.repo_name(repo), pr) if pr is not None else None
    print(f"thennow verify: {base[:10]}..{head[:10]}"
          + (f", posting on #{pr}" if pr is not None else ", writing a local page"))
    local = head != gitio.resolve(repo, "HEAD")
    run, where = _record(args, repo, base, head, "", pr, target, local)
    result = outcome(run)
    print(f"result: {result}")
    _summary(args.json, run, result, pr, where, posted=target is not None)
    return {UNEXPECTED: 3, UNVERIFIED: 4}.get(result, 0)


def _summary(path: Path | None, run: Run, result: str, pr: int | None, where: str,
             *, posted: bool) -> None:
    """A short JSON summary for an agent or a CI job to read."""
    if path is None:
        return
    summary = {"result": result, "base": run.base, "head": run.head, "pr": pr,
               "comment" if posted else "report": where,
               "screens": [{"name": j.name, "control": j.kind == CONTROL,
                            "status": j.status, "detail": j.detail}
                           for j in run.journeys],
               "skipped": run.skipped}
    path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


def _record(args: argparse.Namespace, repo: Path, base: str, head: str, title: str,
            pr: int | None, target: tuple[str, int] | None,
            local: bool = False) -> tuple[Run, str]:
    """Record, then post on `target` or write a local page: the comment's or page's place."""
    recorder = Recorder(finder.HOME, repo, avd=args.avd, setup=args.setup,
                        noise=not args.no_noise_check, controls=args.controls,
                        build_args=args.build_arg, apks=_apks(args), choice=_choice(args))
    run, folder = recorder.record(base, head, args.platform or "", args.framework or "",
                                  args.subdir, pr, title)
    run.local = local
    data = run.to_dict()
    for j in run.journeys:
        tag = " [control]" if j.kind == CONTROL else ""
        print(f"  {j.name}{tag}: {j.status}" + (f" ({j.detail})" if j.detail else ""))
    if target is None or args.no_post:
        page = publish.page(data, folder)
        print(f"report: {page}")
        return run, str(page)
    name, number = target
    try:
        places = publish.upload(data, folder, name, finder.HOME / "upload")
        url = publish.comment(data, places, name, number)
    except SetupError as err:               # the recording took minutes: never lose it
        raise SetupError(f"{err}\nIt was recorded but not posted. See it here: "
                         f"{publish.page(data, folder)}") from err
    shutil.rmtree(finder.HOME / "upload", ignore_errors=True)
    print(f"posted: {url}")
    if not args.keep:
        remove_media(folder)                # the upload is confirmed (R27)
        print(f"local videos removed; the report stays in {folder}")
    return run, str(url)


def _choice(args: argparse.Namespace) -> apps.Choice:
    return apps.Choice(getattr(args, "module", ""), getattr(args, "variant", ""),
                       getattr(args, "scheme", ""))


def _apks(args: argparse.Namespace) -> tuple[Path, Path] | None:
    base, head = getattr(args, "base_apk", None), getattr(args, "head_apk", None)
    if base is None and head is None:
        return None
    if base is None or head is None:
        raise SetupError("give both --base-apk and --head-apk, or neither")
    if args.platform == "ios":
        raise SetupError("--base-apk and --head-apk are for Android")
    return base, head


def _watch(args: argparse.Namespace, forever: bool,
           sleep: Callable[[float], None] = time.sleep) -> int:
    repo: Path = args.repo.resolve()
    recorder = Recorder(finder.HOME, repo, setup=args.setup, build_args=args.build_arg,
                        choice=_choice(args))
    done = ""
    try:
        while True:
            fork = gitio.fork_point(repo, args.base)
            if fork != done:
                try:
                    built = recorder.prepare(fork, args.platform, args.framework,
                                             args.subdir)
                except SetupError as err:
                    if not forever:
                        raise
                    print(f"thennow watch: {fork[:10]} not built yet: {err}")
                else:
                    done = fork
                    print(f"ready: {fork[:10]} is built ({built.name})")
            if not forever:
                return 0
            sleep(args.every)
    except KeyboardInterrupt:
        print("thennow watch: stopped")
        return 0


HOOK_MARK = "# thennow pre-push hook"


def _hook(args: argparse.Namespace) -> int:
    repo: Path = args.repo.resolve()
    hooks = Path(gitio.run("git", "rev-parse", "--git-path", "hooks", cwd=repo).strip())
    hook = (hooks if hooks.is_absolute() else repo / hooks) / "pre-push"
    ours = hook.exists() and HOOK_MARK in hook.read_text(encoding="utf-8", errors="replace")
    if args.action == "remove":
        if ours:
            hook.unlink()
            print(f"removed {hook}")
        else:
            print("no thennow pre-push hook here")
        return 0
    if hook.exists() and not ours:
        raise SetupError(f"{hook} exists and is not thennow's: add this line to it instead: "
                         f"{_hook_line(repo, args)}")
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(f"#!/bin/sh\n{HOOK_MARK}: records the pushed commit in the background; "
                    "never blocks the push.\n" + _hook_line(repo, args) + "\nexit 0\n",
                    encoding="utf-8")
    hook.chmod(0o755)
    print(f"installed {hook}")
    return 0


def _hook_line(repo: Path, args: argparse.Namespace) -> str:
    argv = [sys.executable, "-m", "thennow", "start", "--repo", str(repo), "--committed",
            *[a for a in _verify_argv(args) if a != "--committed"]]
    return " ".join(shlex.quote(a) for a in argv) + " >/dev/null 2>&1 || true"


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


def _has_java() -> bool:
    try:
        return bool(java_home())
    except (SetupError, OSError):       # none, or no /usr/libexec/java_home (Linux)
        return False


def _doctor() -> int:
    def check(name: str, ok: bool, fix: str) -> bool:
        print(f"  {'ok  ' if ok else 'MISSING'} {name}" + ("" if ok else f": {fix}"))
        return ok

    print("thennow doctor")
    good = [check("git", shutil.which("git") is not None, "install git")]
    gh = gitio.gh()
    authed = Path(gh).exists() and subprocess.run(
        [gh, "auth", "status"], capture_output=True, check=False).returncode == 0
    good.append(check("GitHub CLI, signed in", authed, "install gh, then gh auth login"))
    good.append(check("ffmpeg", shutil.which("ffmpeg") is not None, "run `thennow setup`"))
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
    good.append(check("Android SDK", sdk is not None,
                      "run `thennow setup`, or set ANDROID_HOME"))
    if sdk is not None:
        good.append(check("adb", tool("adb") is not None, "sdkmanager platform-tools"))
        good.append(check("emulator", tool("emulator") is not None, "sdkmanager emulator"))
        good.append(check("an emulator image (AVD)", bool(avds()),
                          "run `thennow setup`"))
    good.append(check("Java 17 or newer (not needed with --base-apk/--head-apk)", _has_java(),
                      "install a JDK 17, or run `thennow setup`"))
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
    ws.on(args.platform)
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

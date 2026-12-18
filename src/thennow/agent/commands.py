"""The commands of this package: `start`, `status`, `hook`, `prepare` and `watch`."""

import argparse
import json
import shlex
import sys
import time
from collections.abc import Callable
from pathlib import Path

from mobile_screen_graph import SetupError

from thennow import finder, gitio, options
from thennow.agent.jobs import Jobs
from thennow.run import Recorder

HOOK_MARK = "# thennow pre-push hook"


def add(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Add this package's commands to the `thennow` command."""
    start = commands.add_parser(
        "start", help="start `verify` in the background and return at once",
        description="Start `thennow verify` as a job; `thennow status` says how it is doing. "
                    "One job runs at a time.")
    options.add_verify_flags(start)
    status = commands.add_parser("status", help="how a background job is doing")
    status.add_argument("job", nargs="?", default="", help="the job id (default: the latest)")
    hook = commands.add_parser(
        "hook", help="start `verify` on every git push, in the background",
        description="Install a pre-push hook that starts `thennow verify --committed` as a "
                    "background job with these options. It never blocks or fails the push.")
    hook.add_argument("action", choices=["install", "remove"])
    options.add_verify_flags(hook)
    for name, words in (("prepare", "build where the branch left the default branch, ahead "
                                    "of time, so the next verify builds only the change"),
                        ("watch", "keep doing `prepare` as the branch moves, until stopped")):
        cmd = commands.add_parser(name, help=words)
        cmd.add_argument("--base", default="", metavar="BRANCH")
        options.add_app_flags(cmd)
        if name == "watch":
            cmd.add_argument("--every", type=int, default=60, metavar="SECONDS",
                             help="how often to look at the branch (default 60)")


def run(args: argparse.Namespace) -> int | None:
    """Run `args` when it is one of this package's commands; None when it is not."""
    if args.command == "start":
        job = Jobs(finder.HOME).start(args.repo.resolve(), options.verify_argv(args))
        print(f"started job {job}: `thennow status {job}` says how it is doing")
        return 0
    if args.command == "status":
        print(json.dumps(Jobs(finder.HOME).status(args.job), indent=2))
        return 0
    if args.command == "hook":
        return hook(args)
    if args.command in ("prepare", "watch"):
        return watch(args, forever=args.command == "watch")
    return None


def watch(args: argparse.Namespace, forever: bool,
          sleep: Callable[[float], None] = time.sleep) -> int:
    repo: Path = args.repo.resolve()
    recorder = Recorder(finder.HOME, repo, options=options.from_args(args))
    done = ""
    try:
        while True:
            fork = gitio.fork_point(repo, args.base)
            if fork != done:
                try:
                    built = recorder.prepare(fork, args.platform or "", args.framework or "",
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


def hook(args: argparse.Namespace) -> int:
    repo: Path = args.repo.resolve()
    hooks = Path(gitio.run("git", "rev-parse", "--git-path", "hooks", cwd=repo).strip())
    file = (hooks if hooks.is_absolute() else repo / hooks) / "pre-push"
    ours = file.exists() and HOOK_MARK in file.read_text(encoding="utf-8", errors="replace")
    if args.action == "remove":
        if ours:
            file.unlink()
            print(f"removed {file}")
        else:
            print("no thennow pre-push hook here")
        return 0
    if file.exists() and not ours:
        raise SetupError(f"{file} exists and is not thennow's: add this line to it instead: "
                         f"{_hook_line(repo, args)}")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f"#!/bin/sh\n{HOOK_MARK}: records the pushed commit in the background; "
                    "never blocks the push.\n" + _hook_line(repo, args) + "\nexit 0\n",
                    encoding="utf-8")
    file.chmod(0o755)
    print(f"installed {file}")
    return 0


def _hook_line(repo: Path, args: argparse.Namespace) -> str:
    argv = [sys.executable, "-m", "thennow", "start", "--repo", str(repo), "--committed",
            *[a for a in options.verify_argv(args) if a != "--committed"]]
    return " ".join(shlex.quote(a) for a in argv) + " >/dev/null 2>&1 || true"

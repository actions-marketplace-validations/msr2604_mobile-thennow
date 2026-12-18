"""Background jobs: `thennow verify` started now and asked about later.

A run takes minutes, longer than a coding agent should wait on one command, so `thennow
start` starts it as a job and returns at once, and `thennow status` reads how it is doing.
A job is a folder in ~/.thennow/jobs (its command, log, process id and summary), so its
state outlives whoever started it. One job runs at a time: they share the emulator.
"""

import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from mobile_screen_graph import SetupError

TAIL_LINES = 15
_JOB = re.compile(r"\d{8}-\d{6}-\d{3}")     # the shape `start` names jobs with


class Jobs:
    def __init__(self, home: Path, spawn: Callable[[list[str], Path, Path], int] | None = None
                 ) -> None:
        self.root = home / "jobs"
        self._spawn = spawn or _spawn

    def start(self, repo: Path, options: Iterable[str] = ()) -> str:
        """Start `thennow verify` on `repo` with more `options` (see `options`)."""
        busy = self.running()
        if busy:
            raise SetupError(f"job {busy} is still running (one at a time: they share the "
                             "emulator); see its status")
        if not (repo / ".git").exists():
            raise SetupError(f"{repo} is not a git checkout")
        job = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() // 1_000_000 % 1000:03d}"
        folder = self.root / job
        folder.mkdir(parents=True, exist_ok=False)
        cmd = [sys.executable, "-m", "thennow", "verify", "--repo", str(repo),
               "--json", str(folder / "summary.json"), *options]
        (folder / "command.json").write_text(json.dumps(cmd) + "\n", encoding="utf-8")
        pid = self._spawn(cmd, repo, folder / "log.txt")
        (folder / "pid").write_text(str(pid), encoding="utf-8")
        return job

    def status(self, job: str = "") -> dict[str, Any]:
        job = job or self.latest()
        if job and not _JOB.fullmatch(job):
            raise SetupError(f"no job {job!r}")     # never a path out of the jobs folder
        folder = self.root / job
        if not job or not (folder / "command.json").exists():
            raise SetupError(f"no job {job!r}" if job else "no job has been started")
        log = folder / "log.txt"
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines() \
            if log.exists() else []
        answer: dict[str, Any] = {"job": job, "log_tail": lines[-TAIL_LINES:]}
        summary = folder / "summary.json"
        if _alive(folder):
            answer["state"] = "running"
        elif summary.exists():
            answer["state"] = "done"
            answer["summary"] = json.loads(summary.read_text(encoding="utf-8"))
        else:
            answer["state"] = "failed"          # ended before it could write a summary
        return answer

    def latest(self) -> str:
        names = sorted(p.name for p in self.root.glob("*") if (p / "command.json").exists()) \
            if self.root.is_dir() else []
        return names[-1] if names else ""

    def running(self) -> str:
        if not self.root.is_dir():
            return ""
        return next((p.name for p in sorted(self.root.glob("*")) if _alive(p)), "")


def _spawn(cmd: list[str], cwd: Path, log: Path) -> int:
    with log.open("w", encoding="utf-8") as out:
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True,
                                env={**os.environ, "PYTHONUNBUFFERED": "1"})
    return proc.pid


def _alive(folder: Path) -> bool:
    try:
        pid = int((folder / "pid").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # a finished child of this process stays a zombie until reaped: reap it, then it is gone
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        return True                             # not our child, and it exists
    return done == 0

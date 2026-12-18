"""thennow for coding agents: background verify jobs, and an MCP server over stdio.

A run takes minutes, longer than an agent should wait on one tool call, so `verify_start`
starts `thennow verify` as a job and answers at once, and `verify_status` reads how the job
is doing. A job is a folder in ~/.thennow/jobs (its command, log, process id and summary),
so its state outlives the server that started it. One job runs at a time: they share the
emulator.
"""

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, TextIO

from mobile_screen_graph import SetupError

from thennow import __version__

PROTOCOL = "2025-06-18"
TAIL_LINES = 15


# ---- jobs ------------------------------------------------------------------------------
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


def options(platform: str = "", base: str = "", setup: str = "",
            build_args: Iterable[str] = (), post: bool = True,
            committed: bool = False) -> list[str]:
    """`thennow verify` options, from named values."""
    out = ["--platform", platform] if platform else []
    out += ["--base", base] if base else []
    out += ["--setup", setup] if setup else []
    out += [f"--build-arg={a}" for a in build_args]
    out += [] if post else ["--no-post"]
    out += ["--committed"] if committed else []
    return out


# ---- the MCP server --------------------------------------------------------------------
_TOOLS = [
    {"name": "verify_start",
     "description": "Start recording the mobile screens the work in a git checkout changes, "
                    "committed or not, before and after. Answers at once with a job id; a run "
                    "takes 5 to 30 minutes. Posts one comment on the branch's open pull "
                    "request, or writes a local page. Never signs in to the app.",
     "inputSchema": {"type": "object", "properties": {
         "repo": {"type": "string", "description": "absolute path of the app's checkout"},
         "platform": {"type": "string", "enum": ["android", "ios"]},
         "base": {"type": "string", "description": "branch to compare with (default: the "
                                                   "remote's default branch)"},
         "setup": {"type": "string", "description": "the project's own setup command"},
         "build_args": {"type": "array", "items": {"type": "string"},
                        "description": "more arguments for the build tool"},
         "post": {"type": "boolean", "description": "post on the pull request (default "
                                                    "true)"},
         "committed": {"type": "boolean", "description": "record the last commit only, "
                                                         "not uncommitted work"}},
         "required": ["repo"]}},
    {"name": "verify_status",
     "description": "How a verify job is doing: running, done (with the result: changed, no "
                    "visible change, no screen affected, unexpected change or could not "
                    "verify, and every screen's status) or failed (see the log).",
     "inputSchema": {"type": "object", "properties": {
         "job": {"type": "string", "description": "the job id (default: the latest)"}}}},
]


def serve(jobs: Jobs, inp: TextIO = sys.stdin, out: TextIO = sys.stdout) -> None:
    """Answer MCP requests, one JSON-RPC message per line, until the input ends."""
    for line in inp:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            _send(out, {"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700, "message": "not JSON"}})
            continue
        if "id" not in msg:
            continue                            # a notification: nothing to answer
        try:
            result = _answer(jobs, msg.get("method", ""), msg.get("params") or {})
        except LookupError as err:
            _send(out, {"jsonrpc": "2.0", "id": msg["id"],
                        "error": {"code": -32601, "message": str(err)}})
            continue
        _send(out, {"jsonrpc": "2.0", "id": msg["id"], "result": result})


def _answer(jobs: Jobs, method: str, params: dict[str, Any]) -> dict[str, Any]:
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion", PROTOCOL),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "thennow", "version": __version__}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": _TOOLS}
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        try:
            if name == "verify_start":
                if not args.get("repo"):
                    raise SetupError("give repo: the absolute path of the app's checkout")
                job = jobs.start(Path(str(args["repo"])).expanduser().resolve(), options(
                    str(args.get("platform", "")), str(args.get("base", "")),
                    str(args.get("setup", "")), [str(a) for a in args.get("build_args", [])],
                    bool(args.get("post", True)), bool(args.get("committed", False))))
                data: dict[str, Any] = {"job": job, "state": "running",
                                        "next": "ask verify_status in a few minutes"}
            elif name == "verify_status":
                data = jobs.status(str(args.get("job", "")))
            else:
                raise LookupError(f"no tool {name!r}")
        except SetupError as err:
            return {"content": [{"type": "text", "text": f"thennow: {err}"}], "isError": True}
        return {"content": [{"type": "text", "text": json.dumps(data, indent=2)}]}
    raise LookupError(f"no method {method!r}")


def _send(out: TextIO, msg: dict[str, Any]) -> None:
    out.write(json.dumps(msg) + "\n")
    out.flush()

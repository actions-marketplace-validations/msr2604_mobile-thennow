import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from mobile_screen_graph import SetupError

from thennow.agent import Jobs


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "app"
    (repo / ".git").mkdir(parents=True)
    return repo


def _jobs(tmp_path: Path, script: str) -> tuple[Jobs, list[list[str]]]:
    """Jobs whose process is a short Python script, not a real run."""
    started: list[list[str]] = []

    def spawn(cmd: list[str], cwd: Path, log: Path) -> int:
        started.append(cmd)
        summary = cmd[cmd.index("--json") + 1]
        with log.open("w") as out:
            proc = subprocess.Popen([sys.executable, "-c", script, summary], cwd=cwd,
                                    stdout=out, stderr=subprocess.STDOUT)
        return proc.pid

    return Jobs(tmp_path / "home", spawn), started


DONE = ("import json, sys; print('building'); "
        "json.dump({'result': 'changed'}, open(sys.argv[1], 'w'))")
SLOW = "import time; time.sleep(30)"
CRASH = "raise SystemExit('the build failed')"


def _wait(jobs: Jobs, job: str) -> dict[str, Any]:
    for _ in range(100):
        answer = jobs.status(job)
        if answer["state"] != "running":
            return answer
        subprocess.run([sys.executable, "-c", "import time; time.sleep(0.05)"], check=True)
    raise AssertionError("the job did not end")


def test_a_job_runs_verify_in_the_background_and_reports_its_summary(tmp_path: Path) -> None:
    jobs, started = _jobs(tmp_path, DONE)
    job = jobs.start(_repo(tmp_path), ["--platform", "android",
                                       "--build-arg=--dart-define=A=b", "--no-post",
                                       "--committed"])
    cmd = started[0]
    assert cmd[1:4] == ["-m", "thennow", "verify"]
    assert cmd[cmd.index("--platform"):cmd.index("--platform") + 2] == ["--platform", "android"]
    assert "--build-arg=--dart-define=A=b" in cmd
    assert "--no-post" in cmd
    assert "--committed" in cmd
    answer = _wait(jobs, job)
    assert answer["state"] == "done"
    assert answer["summary"] == {"result": "changed"}
    assert answer["log_tail"] == ["building"]
    assert jobs.status()["job"] == job               # the latest, by default


def test_a_job_that_ends_without_a_summary_failed(tmp_path: Path) -> None:
    jobs, _ = _jobs(tmp_path, CRASH)
    answer = _wait(jobs, jobs.start(_repo(tmp_path)))
    assert answer["state"] == "failed"
    assert "the build failed" in answer["log_tail"][-1]


def test_one_job_at_a_time(tmp_path: Path) -> None:
    jobs, _ = _jobs(tmp_path, SLOW)
    repo = _repo(tmp_path)
    job = jobs.start(repo)
    try:
        with pytest.raises(SetupError, match="still running"):
            jobs.start(repo)
    finally:
        os.kill(int((jobs.root / job / "pid").read_text()), 9)
    assert _wait(jobs, job)["state"] == "failed"


def test_status_refuses_a_job_name_that_is_a_path(tmp_path: Path) -> None:
    jobs, _ = _jobs(tmp_path, DONE)
    outside = tmp_path / "home" / "elsewhere"
    outside.mkdir(parents=True)
    (outside / "command.json").write_text("[]")
    (outside / "summary.json").write_text('{"secret": 1}')
    for name in ("../elsewhere", str(outside), "20261218-010101-001/../../elsewhere"):
        with pytest.raises(SetupError, match="no job"):
            jobs.status(name)

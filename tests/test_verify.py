import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from mobile_screen_graph import SetupError

from thennow import cli, gitio, publish
from thennow.run import (
    CHANGED,
    CONTROL,
    NEEDS_SIGN_IN,
    NEW,
    NO_SCREEN,
    NOT_REACHED,
    SAME,
    UNEXPECTED,
    UNVERIFIED,
    Journey,
    Recorder,
    Run,
    outcome,
)
from thennow.workspace import Workspace


def _run(*journeys: Journey, skipped: tuple[str, ...] = ()) -> Run:
    return Run("r1", "/app", "a" * 40, "b" * 40, "android", "native",
               journeys=list(journeys), skipped=list(skipped))


def test_the_outcome_fails_closed() -> None:
    seen = Journey("Home", status=SAME)
    assert outcome(_run(seen)) == SAME
    assert outcome(_run(seen, Journey("Saved", status=CHANGED))) == CHANGED
    assert outcome(_run(Journey("Topic", status=NEW))) == CHANGED
    # a control that changed outranks everything
    assert outcome(_run(seen, Journey("Search", CONTROL, status=UNEXPECTED))) == UNEXPECTED
    # nothing the change reaches was compared: a control alone proves nothing about it
    assert outcome(_run(Journey("Account", status=NEEDS_SIGN_IN),
                        Journey("Search", CONTROL, status=SAME))) == UNVERIFIED
    assert outcome(_run(Journey("Deep", status=NOT_REACHED))) == UNVERIFIED
    assert outcome(_run()) == NO_SCREEN
    assert outcome(_run(skipped=("Deep: past the cap",))) == UNVERIFIED


def _verify(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, run: Run, pr: int | None,
            *extra: str) -> tuple[int, dict[str, Any], list[tuple[str, int]]]:
    posted: list[tuple[str, int]] = []
    monkeypatch.setattr(gitio, "fork_point", lambda _repo, _base: "a" * 40)
    monkeypatch.setattr(gitio, "snapshot", lambda _repo: "b" * 40)
    monkeypatch.setattr(gitio, "resolve", lambda _repo, _name: "c" * 40)
    monkeypatch.setattr(gitio, "branch_pull_request", lambda _repo: pr)
    monkeypatch.setattr(publish, "repo_name", lambda _repo: "me/app")
    monkeypatch.setattr(publish, "page", lambda _d, folder: folder / "report.html")
    monkeypatch.setattr(publish, "upload", lambda *_a: {})
    monkeypatch.setattr(publish, "comment",
                        lambda _d, _p, name, n: posted.append((name, n)) or "https://c")
    monkeypatch.setattr(Recorder, "record", lambda *_a, **_k: (run, tmp_path))
    out = tmp_path / "summary.json"
    code = cli.main(["verify", "--repo", str(tmp_path), "--keep", "--json", str(out), *extra])
    return code, json.loads(out.read_text()), posted


def test_verify_posts_on_the_branchs_pull_request_and_writes_a_summary(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = _run(Journey("Saved", status=CHANGED), Journey("Home", CONTROL, status=SAME))
    code, summary, posted = _verify(tmp_path, monkeypatch, run, 7)
    assert code == 0
    assert posted == [("me/app", 7)]
    assert summary["result"] == CHANGED
    assert summary["comment"] == "https://c"
    assert [s["name"] for s in summary["screens"]] == ["Saved", "Home"]
    assert summary["screens"][1]["control"]
    assert run.local                     # the snapshot is not HEAD: uncommitted work


def test_the_comment_says_when_uncommitted_work_was_recorded() -> None:
    data = _run(Journey("Saved", status=CHANGED)).to_dict()
    data |= {"version": "0.1", "seconds": {}, "pr_class": "direct"}
    assert "uncommitted" not in publish.render(data, lambda rel, raw: rel, {})
    data["local"] = True
    assert "uncommitted work" in publish.render(data, lambda rel, raw: rel, {})


def test_verify_without_a_pull_request_writes_a_page_and_says_what_it_could_not_check(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = _run(Journey("Account", status=NEEDS_SIGN_IN))
    code, summary, posted = _verify(tmp_path, monkeypatch, run, None)
    assert code == 4
    assert posted == []
    assert summary["result"] == UNVERIFIED
    assert summary["report"].endswith("report.html")


def test_an_unexpected_change_has_its_own_exit_code(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = _run(Journey("Saved", status=SAME), Journey("Home", CONTROL, status=UNEXPECTED))
    code, _summary, posted = _verify(tmp_path, monkeypatch, run, 7, "--no-post")
    assert code == 3
    assert posted == []


def test_start_passes_every_verify_option_on(tmp_path: Path) -> None:
    given = ["--platform", "android", "--base", "dev", "--setup", "make prep",
             "--build-arg=--dart-define=A=b", "--no-post", "--committed", "--framework",
             "flutter", "--subdir", "app", "--avd", "Pixel", "--no-noise-check",
             "--controls=1", "--keep"]
    args = cli._parser().parse_args(["start", "--repo", str(tmp_path), *given])
    again = cli._parser().parse_args(["verify", *cli._verify_argv(args)])
    for name in ("platform", "base", "setup", "build_arg", "no_post", "committed", "framework",
                 "subdir", "avd", "no_noise_check", "controls", "keep"):
        assert getattr(again, name) == getattr(args, name), name


def test_the_pre_push_hook_starts_a_job_and_never_blocks_the_push(tmp_path: Path) -> None:
    repo = tmp_path / "app"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    hook = repo / ".git" / "hooks" / "pre-push"
    assert cli.main(["hook", "install", "--repo", str(repo), "--platform", "android"]) == 0
    text = hook.read_text()
    assert cli.HOOK_MARK in text
    assert "-m thennow start --repo" in text
    assert "--committed --platform android" in text
    assert text.rstrip().endswith("exit 0")
    assert hook.stat().st_mode & 0o111
    assert cli.main(["hook", "remove", "--repo", str(repo)]) == 0
    assert not hook.exists()
    hook.write_text("#!/bin/sh\nmake lint\n")              # someone else's hook stays
    assert cli.main(["hook", "install", "--repo", str(repo)]) == 2
    assert hook.read_text() == "#!/bin/sh\nmake lint\n"


def test_a_held_copy_turns_a_second_user_away_at_once(tmp_path: Path) -> None:
    repo = tmp_path / "app"
    repo.mkdir()
    one, two = Workspace(tmp_path / "home", repo), Workspace(tmp_path / "home", repo)
    with (one.lock(), pytest.raises(SetupError, match="another thennow run"),
          two.lock(wait=False)):
        pass
    with two.lock(wait=False):
        pass


def test_watch_builds_each_new_fork_point_once_and_retries_a_busy_copy(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    forks = iter(["a" * 40, "a" * 40, "a" * 40, "b" * 40, "b" * 40])
    answers = iter([SetupError("another thennow run is using this repository's copy"),
                    tmp_path / "a.apk", tmp_path / "b.apk"])
    built: list[str] = []

    def prepare(_self: Recorder, fork: str, *_a: str) -> Path:
        built.append(fork)
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def sleep(_s: float) -> None:
        if len(built) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(gitio, "fork_point", lambda _r, _b: next(forks))
    monkeypatch.setattr(Recorder, "prepare", prepare)
    args = cli._parser().parse_args(["watch", "--repo", str(tmp_path)])
    assert cli._watch(args, forever=True, sleep=sleep) == 0
    assert built == ["a" * 40, "a" * 40, "b" * 40]     # busy, built, then the new fork point

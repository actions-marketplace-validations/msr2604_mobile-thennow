"""Posting: the media branch and the one comment, with a real git and a stand-in gh."""

import subprocess
from pathlib import Path

import pytest
from mobile_screen_graph import SetupError

from thennow import gitio, publish
from thennow.verdict import Run


def git(where: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=where,
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def remote(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """GitHub is a folder here: what would go to github.com goes to it."""
    place = tmp_path / "remote.git"
    place.mkdir()
    git(place, "init", "-q", "--bare")
    real = gitio.run
    monkeypatch.setattr(gitio, "run", lambda tool, *args, cwd: real(tool, *[
        str(place) if a.startswith("https://github.com/") else a for a in args], cwd=cwd))
    monkeypatch.setattr(publish, "gh", lambda: "gh")
    return place


def run_of(tmp_path: Path, name: str, pr: int | None) -> Run:
    gif = tmp_path / name / "saved" / "after.gif"
    gif.parent.mkdir(parents=True)
    gif.write_text(name)
    return Run.from_dict({"id": name, "pr": pr, "journeys": [
        {"name": "Saved", "files": {"after_gif": str(gif), "before": "/gone.mp4"}}]})


def on_branch(remote: Path) -> list[str]:
    return git(remote, "ls-tree", "-r", "--name-only", publish.BRANCH).splitlines()


def test_the_branch_keeps_the_last_run_of_each_pull_request(tmp_path: Path, remote: Path) -> None:
    def upload(name: str, pr: int | None) -> dict[str, str]:
        return publish.upload(run_of(tmp_path, name, pr), tmp_path, "me/app", tmp_path / "work")

    assert upload("r1", 7) == {"Saved/after_gif": "pr-7/r1/saved/after.gif"}
    upload("r2", 8)
    upload("r3", 7)
    upload("r4", None)
    upload("r5", None)
    assert on_branch(remote) == ["diff/r4/saved/after.gif", "diff/r5/saved/after.gif",
                                 "pr-7/r3/saved/after.gif", "pr-8/r2/saved/after.gif"]


def test_a_push_somebody_else_got_in_before_is_made_again(tmp_path: Path, remote: Path,
                                                          monkeypatch: pytest.MonkeyPatch
                                                          ) -> None:
    publish.upload(run_of(tmp_path, "r1", 7), tmp_path, "me/app", tmp_path / "work")
    through = gitio.run
    pushed: list[int] = []

    def run(tool: str, *args: str, cwd: Path) -> str:
        if "push" in args and not pushed:
            pushed.append(1)
            other = tmp_path / "other"
            git(tmp_path, "clone", "-q", "-b", publish.BRANCH, str(remote), str(other))
            (other / "theirs").write_text("x")
            git(other, "add", "-A")
            git(other, "commit", "-qm", "theirs")
            git(other, "push", "-q")
        return through(tool, *args, cwd=cwd)

    monkeypatch.setattr(gitio, "run", run)
    monkeypatch.setenv("GIT_COMMITTER_NAME", "t")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "t@t")
    publish.upload(run_of(tmp_path, "r2", 8), tmp_path, "me/app", tmp_path / "work")
    assert on_branch(remote) == ["pr-7/r1/saved/after.gif", "pr-8/r2/saved/after.gif", "theirs"]


RUN = Run.from_dict({"id": "r", "base": "a" * 40, "head": "b" * 40, "platform": "android",
                     "pr_class": "none", "version": "0", "journeys": []})


@pytest.mark.parametrize(("found", "call"), [("", "POST"), ("41\n42\n", "PATCH")])
def test_there_is_one_comment_and_it_is_thennows_own(monkeypatch: pytest.MonkeyPatch,
                                                     found: str, call: str) -> None:
    asked: list[tuple[str, ...]] = []

    def run(_tool: str, *args: str, cwd: Path) -> str:
        asked.append(args)
        return found if args[0] == "pr" else "https://github.com/me/app/pull/7#issuecomment-41"

    monkeypatch.setattr(gitio, "run", run)
    monkeypatch.setattr(publish, "gh", lambda: "gh")
    assert publish.comment(RUN, {}, "me/app", 7).startswith("https://")
    look, write = asked
    assert "viewerDidAuthor" in look[look.index("--jq") + 1]   # never another's comment
    assert write[write.index("-X") + 1] == call
    assert write[3].endswith("comments/41" if found else "issues/7/comments")


def test_a_comment_github_does_not_confirm_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gitio, "run", lambda *_a, **_k: "")
    monkeypatch.setattr(publish, "gh", lambda: "gh")
    with pytest.raises(SetupError, match="did not confirm"):
        publish.comment(RUN, {}, "me/app", 7)


def test_an_address_from_the_app_is_not_made_a_link() -> None:
    """GitHub turns a bare address into a link: a label must not send a reader anywhere."""
    said = publish._md("go to https://evil.example or www.evil.example")
    assert "https://" not in said
    assert "www." not in said

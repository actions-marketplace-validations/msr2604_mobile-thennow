"""The whole path: a git repository, a diff between two commits, the report."""

import json
import subprocess
from pathlib import Path

import pytest
from journey_core.errors import DeviceError

from conftest import Write
from test_react_native import FILES
from thennow import cli, finder, gitio, options, paths
from thennow.cli import main
from thennow.gitio import FileChange
from thennow.report import PrClass, Report
from thennow.run import Recorder
from thennow.verdict import CONTROL, SAME, UNEXPECTED, Journey, Run


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True,
                          text=True).stdout.strip()


@pytest.fixture
def repo(app: Write, tmp_path_factory: pytest.TempPathFactory,
         monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(finder, "HOME", tmp_path_factory.mktemp("home"))
    root = app(FILES)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one")
    profile = root / "src/screens/Profile.tsx"
    profile.write_text(profile.read_text().replace("Profile</Text>", "Your profile</Text>"))
    (root / "README.md").write_text("notes\n")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "two")
    return root


def test_diff_to_json(repo: Path, tmp_path_factory: pytest.TempPathFactory,
                      capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path_factory.mktemp("out") / "report.json"
    code = main(["screens", "--repo", str(repo), "--diff", "HEAD~1..HEAD",
                 "--platform", "ios", "--json", str(out)])
    assert code == 0
    assert "Profile" in capsys.readouterr().out
    report = json.loads(out.read_text())
    assert report["schema"] == 1
    assert report["pr_class"] == "direct"
    assert [p["name"] for p in report["picks"]] == ["Profile"]
    assert {s["file"] for s in report["skipped"]} == {"README.md"}
    assert not any(finder.HOME.joinpath("runs").iterdir())     # the copy is gone


def test_bad_range_is_a_setup_error(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["screens", "--repo", str(repo), "--diff", "HEAD"]) == 2
    assert "BASE..HEAD" in capsys.readouterr().err


# ---- what cannot be judged is said, never filed as "cannot matter" ---------------------------
@pytest.mark.parametrize(("path", "kind"), [
    ("app/src/main/java/com/x/SearchActivity.java", "unread"),     # Java in a Kotlin app
    ("ios/App/AppDelegate.m", "unread"),
    ("android/app/src/main/cpp/native-lib.cpp", "unread"),
    ("app/src/main/AndroidManifest.xml", "resource"),
    ("ios/App/Info.plist", "resource"),
    ("app/src/main/kotlin/com/x/Home.kt", "code"),
    ("README.md", "ignored"),
    ("gradle/wrapper/gradle-wrapper.properties", "ignored"),
    ("app/src/test/java/com/x/HomeTest.java", "ignored"),
    ("data/notes.bin", "ignored"),
])
def test_files_are_sorted_by_whether_they_can_change_a_screen(path: str, kind: str) -> None:
    assert paths.bucket(path, (".kt",))[0].value == kind


def test_code_the_finder_cannot_read_is_not_called_no_change(app: Write) -> None:
    root = app(FILES)
    java = FileChange("src/legacy/SearchActivity.java", "M", [3], ["a"], ["b"])
    report = finder.find(root, [java], "android", "react-native")
    assert report.pr_class is PrClass.NONE
    assert report.picks == []
    assert report.unjudged == ["changed code thennow could not read: SearchActivity.java"]
    docs = finder.find(root, [FileChange("README.md", "M", [1], ["a"], ["b"])], "android",
                       "react-native")
    assert docs.unjudged == []                             # nothing that can change a screen
    manifest = FileChange("android/app/src/main/AndroidManifest.xml", "M", [2], ["a"], ["b"])
    report = finder.find(root, [manifest], "android", "react-native")
    assert report.pr_class is PrClass.NO_SOURCE            # a visible change is possible
    assert report.unjudged == []


def test_many_unread_files_are_named_in_short() -> None:
    report = Report("a", "b", "android", "x", unread=[f"a/F{n}.java" for n in range(7)],
                    unreached=["Repo"])
    assert finder._unjudged(report) == [
        "changed code thennow could not read: F0.java, F1.java, F2.java, F3.java and 3 more",
        "changed code no screen was linked to: Repo"]
    report.notes.append(finder.NO_SCREENS)
    assert finder._unjudged(report)[0] == "no screens were found in this app's code"


# ---- run: what CI reads ------------------------------------------------------------------
def _recorded(monkeypatch: pytest.MonkeyPatch, *journeys: Journey) -> None:
    run = Run("r1", "/app", "a" * 40, "b" * 40, "android", "native", journeys=list(journeys))
    monkeypatch.setattr(cli, "_record", lambda *_a, **_k: (run, "/tmp/report.html"))


def test_run_fails_the_job_on_an_alarm_only_when_asked(repo: Path, tmp_path: Path,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    _recorded(monkeypatch, Journey("Home", status=SAME),
              Journey("Search", CONTROL, status=UNEXPECTED))
    out = tmp_path / "out.json"
    args = ["run", "--repo", str(repo), "--diff", "HEAD~1..HEAD", "--no-post"]
    assert main([*args, "--json", str(out)]) == 0
    assert main([*args, "--fail-on-alarm"]) == 3
    summary = json.loads(out.read_text())
    assert summary["result"] == "unexpected change"
    assert summary["report"] == "/tmp/report.html"
    assert {"name": "Search", "control": True, "status": "unexpected change",
            "detail": ""} in summary["screens"]
    _recorded(monkeypatch, Journey("Home", status=SAME))
    assert main([*args, "--fail-on-alarm"]) == 0           # no alarm: the job passes


def test_background_jobs_keep_the_given_apks(tmp_path: Path) -> None:
    args = cli._parser().parse_args(["start", "--base-apk", "base.apk", "--head-apk",
                                     str(tmp_path / "head.apk"), "--no-post"])
    argv = options.verify_argv(args)
    assert argv[argv.index("--base-apk") + 1] == str(Path("base.apk").resolve())
    assert argv[argv.index("--head-apk") + 1] == str(tmp_path / "head.apk")
    plain = options.verify_argv(cli._parser().parse_args(["start"]))
    assert "--base-apk" not in plain
    assert "--head-apk" not in plain


def test_paths_are_shown_for_the_platform_asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(finder, "HOME", tmp_path / "home")
    args = ["path", "--repo", str(tmp_path), "--app", "io.app", "--screen", "About"]
    assert main([*args, "--platform", "ios", "--tap", "More"]) == 0
    capsys.readouterr()
    assert main(["path", "--repo", str(tmp_path)]) == 0
    assert "no saved paths" in capsys.readouterr().out
    assert main(["path", "--repo", str(tmp_path), "--platform", "ios"]) == 0
    assert "About: tap “More”" in capsys.readouterr().out


def test_a_device_that_fails_is_said_in_words(monkeypatch: pytest.MonkeyPatch, repo: Path,
                                              capsys: pytest.CaptureFixture[str]) -> None:
    def fail(*_a: object, **_k: object) -> None:
        raise DeviceError("the emulator did not appear in 240 s")

    monkeypatch.setattr(cli, "_record", fail)
    assert main(["run", "--repo", str(repo), "--diff", "HEAD~1..HEAD", "--no-post"]) == 2
    assert "thennow: the emulator did not appear" in capsys.readouterr().err


def test_a_run_uses_the_paths_of_its_platform(tmp_path: Path,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    rec = Recorder(tmp_path / "home", tmp_path, log=lambda _m: None)
    report = Report("a" * 40, "b" * 40, "ios", "swiftui", skipped=[
        {"file": "README.md", "why": "documentation"}])
    monkeypatch.setattr(finder, "find_in_repo", lambda *_a: report)
    monkeypatch.setattr(rec, "_after_only", lambda *_a: (None, tmp_path))
    rec.record("a", "b")
    assert rec.ws.paths_file.name.endswith(".ios.json")


def test_a_pull_request_from_a_fork_is_not_built_unless_trusted(
        repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    asked: list[int] = []

    def fork(_repo: Path, number: int) -> bool:
        asked.append(number)
        return True

    monkeypatch.setattr(gitio, "from_fork", fork)
    monkeypatch.setattr(gitio, "pull_request", lambda *_a: ("HEAD~1", "HEAD", "t"))
    _recorded(monkeypatch, Journey("Home", status=SAME))
    args = ["run", "--repo", str(repo), "--pr", "7", "--no-post"]
    assert main(args) == 2
    assert "comes from a fork" in capsys.readouterr().err
    assert main([*args, "--trust-pr"]) == 0
    assert main([*args, "--base-apk", "a.apk", "--head-apk", "b.apk"]) == 0
    assert asked == [7]                    # neither --trust-pr nor APKs ask GitHub
    monkeypatch.setattr(gitio, "from_fork", lambda *_a: False)
    assert main(args) == 0                 # the repository's own branch is built


@pytest.mark.parametrize(("data", "fork"), [
    ({"isCrossRepository": True, "state": "OPEN"}, True),
    ({"isCrossRepository": True, "state": "MERGED"}, False),    # merged: the repo's own now
    ({"isCrossRepository": False, "state": "OPEN"}, False)])
def test_github_says_whether_a_pull_request_is_a_strangers(
        data: dict[str, object], fork: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gitio, "run", lambda *_a, **_k: json.dumps(data))
    assert gitio.from_fork(Path(), 7) is fork


def test_a_line_from_the_app_cannot_command_the_job(capsys: pytest.CaptureFixture[str]) -> None:
    """GitHub reads a log line that starts with `::` as a command."""
    cli._say("::error::boom: could not reach\n  ::warning::x\nSaved: no visible change")
    assert capsys.readouterr().out == (": :error::boom: could not reach\n"
                                       "  : :warning::x\nSaved: no visible change\n")


def _repo_with(tmp_path: Path, files: dict[str, str]) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    for n, (name, text) in enumerate(files.items()):
        (repo / name).write_text(text)
        for cmd in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit",
                                    "-qm", str(n)]):
            if n == 0 and cmd[0] == "add":
                subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", *cmd], cwd=repo, check=True)
    return repo


def test_first_mistakes_get_plain_words(tmp_path: Path,
                                        capsys: pytest.CaptureFixture[str]) -> None:
    """A wrong branch name, a folder that is no repository, a repository with no app."""
    repo = _repo_with(tmp_path, {"README.md": "a\n", "notes.txt": "b\n"})
    assert main(["screens", "--repo", str(repo), "--diff", "nope..HEAD"]) == 2
    assert "no commit, branch or tag named 'nope'" in capsys.readouterr().err
    (tmp_path / "plain").mkdir()
    assert main(["screens", "--repo", str(tmp_path / "plain"), "--diff", "a..b"]) == 2
    assert "is not a git repository" in capsys.readouterr().err
    assert main(["screens", "--repo", str(repo), "--diff", "HEAD~1..HEAD"]) == 2
    assert "no Android or iOS app was found" in capsys.readouterr().err


def test_the_version_is_the_same_everywhere() -> None:
    """A release is tagged with the package's version; the files a reader sees agree."""
    root = Path(__file__).parent.parent
    version = cli.__version__
    assert f"\nversion: {version}\n" in (root / "CITATION.cff").read_text()
    assert f"\n## {version} (" in (root / "CHANGELOG.md").read_text()

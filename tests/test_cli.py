"""The whole path: a git repository, a diff between two commits, the report."""

import json
import subprocess
from pathlib import Path

import pytest

from conftest import Write
from test_react_native import FILES
from thennow import finder
from thennow.cli import main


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

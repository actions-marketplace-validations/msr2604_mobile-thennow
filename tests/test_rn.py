from pathlib import Path

import pytest
from mobile_screen_graph import SetupError

from thennow.build import rn


def _touch(root: Path, *names: str) -> None:
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")


def test_package_manager_follows_the_lock_file(tmp_path: Path) -> None:
    _touch(tmp_path, "package-lock.json")
    assert rn.install_command(tmp_path)[:2] == ["npm", "ci"]


def test_modern_yarn_goes_through_corepack(tmp_path: Path) -> None:
    _touch(tmp_path, "yarn.lock", ".yarnrc.yml")
    assert rn.install_command(tmp_path)[:3] == ["corepack", "yarn", "install"]


def test_classic_yarn(tmp_path: Path) -> None:
    _touch(tmp_path, "yarn.lock")
    assert "yarn@1" in rn.install_command(tmp_path)


def test_no_lock_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(SetupError, match="lock file"):
        rn.install_command(tmp_path)


def test_bundle_is_production_and_goes_to_assets(tmp_path: Path) -> None:
    _touch(tmp_path, "index.tsx")
    cmd = rn.bundle_command(tmp_path, tmp_path / "res")
    assert cmd[cmd.index("--dev") + 1] == "false"
    assert cmd[cmd.index("--entry-file") + 1] == "index.tsx"
    assert cmd[cmd.index("--bundle-output") + 1].endswith(
        "android/app/src/main/assets/index.android.bundle")


def test_android_root_needs_a_wrapper(tmp_path: Path) -> None:
    with pytest.raises(SetupError, match="gradlew"):
        rn.android_root(tmp_path)
    _touch(tmp_path, "android/gradlew")
    assert rn.android_root(tmp_path) == tmp_path / "android"


def test_lock_hash_changes_with_the_lock_file(tmp_path: Path) -> None:
    (tmp_path / "package-lock.json").write_text("a")
    first = rn.lock_hash(tmp_path)
    (tmp_path / "package-lock.json").write_text("b")
    assert rn.lock_hash(tmp_path) != first

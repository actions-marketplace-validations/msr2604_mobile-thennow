"""thennow's own folder (`~/.thennow`): a copy of the repository to build in, the cache of
base builds, and saved paths to screens.

The copy is a `git clone --shared` of the user's repository: it borrows the objects, so it
costs little disk, and it never changes the user's checkout or their build folders (R29).
Base and head are built in the same copy one after the other, so the second build is
incremental.
"""

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from thennow import gitio


def key(repo: Path) -> str:
    """A short name for a repository: its folder name and a hash of its path."""
    path = str(repo.resolve())
    return f"{repo.resolve().name}-{hashlib.sha256(path.encode()).hexdigest()[:8]}"


class Workspace:
    def __init__(self, home: Path, repo: Path) -> None:
        self.home = home
        self.repo = repo.resolve()
        self.key = key(repo)
        self.work = home / "work" / self.key
        self.src = self.work / "src"
        self.builds = home / "cache" / "builds" / self.key
        self.paths_file = home / "cache" / "paths" / f"{self.key}.json"

    # ---- the copy ------------------------------------------------------------------
    def checkout(self, commit: str) -> Path:
        """The source at `commit`, in thennow's copy. Files git ignores (build folders)
        are kept between checkouts so builds stay incremental."""
        if not (self.src / ".git").exists():
            self.work.mkdir(parents=True, exist_ok=True)
            gitio.run("git", "clone", "--quiet", "--shared", "--no-checkout", str(self.repo),
                      str(self.src), cwd=self.work)
        if not gitio.has_commit(self.src, f"{commit}^{{commit}}"):
            # A copy of a shallow repository is a plain clone, not one that borrows the
            # repository's objects, so commits made since it was copied must be fetched.
            gitio.run("git", "fetch", "--quiet", "--update-shallow", "origin",
                      "+refs/heads/*:refs/remotes/origin/*", "HEAD", cwd=self.src)
        if not gitio.has_commit(self.src, f"{commit}^{{commit}}"):
            # a pull request's commit is on no branch of the repository: ask for it by id
            gitio.run("git", "fetch", "--quiet", "--update-shallow", "origin", commit,
                      cwd=self.src)
        gitio.run("git", "checkout", "--quiet", "--force", "--detach", commit, cwd=self.src)
        gitio.run("git", "clean", "-fdq", cwd=self.src)
        return self.src

    def remove_copy(self) -> None:
        shutil.rmtree(self.work, ignore_errors=True)

    # ---- built apps -----------------------------------------------------------------
    def cached(self, commit: str, variant: str, ext: str = ".apk"
               ) -> tuple[Path, dict[str, Any]] | None:
        """A build kept from an earlier run: an APK file, or an iOS .app folder."""
        built = self.builds / f"{commit}-{variant}{ext}"
        meta = self.builds / f"{commit}-{variant}.json"
        if built.exists() and meta.exists():
            return built, json.loads(meta.read_text(encoding="utf-8"))
        return None

    def keep(self, commit: str, variant: str, built: Path, meta: dict[str, Any]) -> Path:
        self.builds.mkdir(parents=True, exist_ok=True)
        dest = self.builds / f"{commit}-{variant}{built.suffix}"
        if built.is_dir():
            shutil.rmtree(dest, ignore_errors=True)
            shutil.copytree(built, dest, symlinks=True)
        else:
            shutil.copy2(built, dest)
        (self.builds / f"{commit}-{variant}.json").write_text(json.dumps(meta, indent=2) + "\n",
                                                              encoding="utf-8")
        return dest

    # ---- saved paths (R12) ------------------------------------------------------------
    def saved_paths(self) -> dict[str, Any]:
        if self.paths_file.exists():
            data: dict[str, Any] = json.loads(self.paths_file.read_text(encoding="utf-8"))
            return data
        return {}

    def save_path(self, app: str, screen: str, steps: list[dict[str, Any]]) -> None:
        data = self.saved_paths()
        data.setdefault(app, {})[screen] = steps
        self.paths_file.parent.mkdir(parents=True, exist_ok=True)
        self.paths_file.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n",
                                   encoding="utf-8")

    def forget_path(self, app: str, screen: str) -> None:
        data = self.saved_paths()
        if data.get(app, {}).pop(screen, None) is not None:
            self.paths_file.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n",
                                       encoding="utf-8")

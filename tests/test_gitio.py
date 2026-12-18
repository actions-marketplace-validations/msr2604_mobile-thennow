import subprocess
from pathlib import Path

from thennow.gitio import _need, fork_point, has_commit, parse_diff, snapshot
from thennow.workspace import Workspace

DIFF = """\
diff --git a/app/Home.kt b/app/Home.kt
index 1111111..2222222 100644
--- a/app/Home.kt
+++ b/app/Home.kt
@@ -3 +3 @@ fun Home() {
-    Text("Hello")
+    Text("Hi")
@@ -10,2 +9,0 @@ fun Home() {
-    Spacer()
-    Divider()
diff --git a/app/New.kt b/app/New.kt
new file mode 100644
index 0000000..3333333
--- /dev/null
+++ b/app/New.kt
@@ -0,0 +1,2 @@
+fun New() {
+}
diff --git a/app/Old.kt b/app/Old.kt
deleted file mode 100644
index 4444444..0000000
--- a/app/Old.kt
+++ /dev/null
@@ -1 +0,0 @@
-fun Old() {}
diff --git a/app/A.kt b/app/B.kt
similarity index 90%
rename from app/A.kt
rename to app/B.kt
index 5555555..6666666 100644
--- a/app/A.kt
+++ b/app/B.kt
@@ -1 +1 @@
-fun A() {}
+fun B() {}
\\ No newline at end of file
"""


def test_parse_diff() -> None:
    home, new, old, moved = parse_diff(DIFF)
    assert (home.path, home.status, home.lines) == ("app/Home.kt", "M", [3, 9])
    assert home.removed == ['    Text("Hello")', "    Spacer()", "    Divider()"]
    assert home.added == ['    Text("Hi")']
    assert (new.path, new.status, new.lines) == ("app/New.kt", "A", [1, 2])
    assert (old.path, old.status) == ("app/Old.kt", "D")
    assert (moved.path, moved.status, moved.added) == ("app/B.kt", "R", ["fun B() {}"])


def test_empty_diff() -> None:
    assert parse_diff("") == []


def test_a_path_with_a_space_loses_the_tab_git_adds() -> None:
    text = (
        "diff --git a/App Onboarding/Step.swift b/App Onboarding/Step.swift\n"
        "index 1..2 100644\n"
        "--- a/App Onboarding/Step.swift\t\n"
        "+++ b/App Onboarding/Step.swift\t\n"
        "@@ -3 +3 @@\n"
        "-old\n"
        "+new\n"
    )
    assert [c.path for c in parse_diff(text)] == ["App Onboarding/Step.swift"]


def test_a_shallow_merge_commit_gets_its_parent(tmp_path: Path) -> None:
    def git(*args: str, cwd: Path) -> str:
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                              text=True).stdout.strip()
    origin = tmp_path / "origin"
    origin.mkdir()
    git("init", "-q", "-b", "main", cwd=origin)
    for n in range(3):
        (origin / "f").write_text(str(n))
        git("add", "f", cwd=origin)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", str(n), cwd=origin)
    head = git("rev-parse", "HEAD", cwd=origin)
    clone = tmp_path / "clone"
    git("clone", "-q", "--depth", "1", f"file://{origin}", str(clone), cwd=tmp_path)
    assert has_commit(clone, head)
    assert not has_commit(clone, f"{head}^1")
    _need(clone, head, 1, parent=True)
    assert has_commit(clone, f"{head}^1")


def test_a_shallow_repository_copy_gets_a_commit_on_no_branch(tmp_path: Path) -> None:
    def git(*args: str, cwd: Path) -> str:
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                              cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
    origin = tmp_path / "origin"
    origin.mkdir()
    git("init", "-q", "-b", "main", cwd=origin)
    for n in range(2):
        (origin / "f").write_text(str(n))
        git("add", "f", cwd=origin)
        git("commit", "-qm", str(n), cwd=origin)
    git("checkout", "-q", "-b", "pr", cwd=origin)
    (origin / "f").write_text("pr")
    git("commit", "-qam", "pr", cwd=origin)
    pr = git("rev-parse", "HEAD", cwd=origin)
    git("checkout", "-q", "main", cwd=origin)
    git("update-ref", "refs/pull/1/head", pr, cwd=origin)
    git("branch", "-qD", "pr", cwd=origin)
    repo = tmp_path / "repo"
    git("clone", "-q", "--depth", "1", f"file://{origin}", str(repo), cwd=tmp_path)
    _need(repo, pr, 1, parent=True)
    src = Workspace(tmp_path / "home", repo).checkout(pr)
    assert (src / "f").read_text() == "pr"


# ---- thennow verify: the work in a checkout ---------------------------------------------
def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def _app(tmp_path: Path) -> Path:
    repo = tmp_path / "app"
    repo.mkdir()
    _git("init", "-q", "-b", "main", cwd=repo)
    (repo / ".gitignore").write_text("build/\n")
    (repo / "Home.kt").write_text("Text(\"Hello\")\n")
    _git("add", "-A", cwd=repo)
    _git("commit", "-qm", "start", cwd=repo)
    return repo


def test_a_snapshot_holds_uncommitted_and_new_files_and_touches_nothing(
        tmp_path: Path) -> None:
    repo = _app(tmp_path)
    head = _git("rev-parse", "HEAD", cwd=repo)
    assert snapshot(repo) == head                       # nothing uncommitted: HEAD itself
    (repo / "Home.kt").write_text("Text(\"Hi\")\n")
    (repo / "New.kt").write_text("fun New() {}\n")
    (repo / "build").mkdir()
    (repo / "build" / "app.apk").write_text("x")
    status = _git("status", "--porcelain", cwd=repo)
    commit = snapshot(repo)
    assert commit != head
    assert _git("rev-parse", f"{commit}^1", cwd=repo) == head
    assert _git("show", f"{commit}:Home.kt", cwd=repo) == "Text(\"Hi\")"
    assert _git("show", f"{commit}:New.kt", cwd=repo) == "fun New() {}"
    assert "build/app.apk" not in _git("ls-tree", "-r", "--name-only", commit, cwd=repo)
    assert _git("status", "--porcelain", cwd=repo) == status     # index and tree as they were
    assert _git("rev-parse", "HEAD", cwd=repo) == head
    src = Workspace(tmp_path / "home", repo).checkout(commit)
    assert (src / "New.kt").read_text() == "fun New() {}\n"


def test_the_fork_point_is_where_the_branch_left_main(tmp_path: Path) -> None:
    repo = _app(tmp_path)
    start = _git("rev-parse", "HEAD", cwd=repo)
    _git("checkout", "-qb", "work", cwd=repo)
    (repo / "Home.kt").write_text("Text(\"Hi\")\n")
    _git("commit", "-qam", "work", cwd=repo)
    _git("checkout", "-q", "main", cwd=repo)
    (repo / "Other.kt").write_text("x\n")
    _git("add", "-A", cwd=repo)
    _git("commit", "-qm", "main moves on", cwd=repo)
    _git("checkout", "-q", "work", cwd=repo)
    assert fork_point(repo) == start
    assert fork_point(repo, "main") == start


def test_a_snapshot_of_a_shallow_clone_reaches_thennows_copy(tmp_path: Path) -> None:
    origin = _app(tmp_path)
    repo = tmp_path / "shallow"
    _git("clone", "-q", "--depth", "1", f"file://{origin}", str(repo), cwd=tmp_path)
    (repo / "Home.kt").write_text("Text(\"Hi\")\n")
    commit = snapshot(repo)
    src = Workspace(tmp_path / "home", repo).checkout(commit)
    assert (src / "Home.kt").read_text() == "Text(\"Hi\")\n"

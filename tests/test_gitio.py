from thennow.gitio import parse_diff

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

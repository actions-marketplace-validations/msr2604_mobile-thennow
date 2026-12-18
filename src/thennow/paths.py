"""Sorting a diff's files before any code is read: which are the app's code, which can
change what is on screen without being code, and which cannot matter at all."""

import re
from enum import StrEnum

from mobile_screen_graph import scan


class Bucket(StrEnum):
    CODE = "code"                  # walked
    DEPENDENCY = "dependency"      # may change the screen; there is no app code to walk
    RESOURCE = "resource"          # strings, images, layouts: same
    SNAPSHOT = "snapshot"          # a screenshot test's saved image: a hint, not a change
    UNREAD = "unread"              # code in a language the finder does not read for this app
    IGNORED = "ignored"            # docs, CI, tests, build tooling


# Files that are words about the project, told by their own name or ending, or by a `docs`
# folder. Names are matched whole and in capitals: `LICENSE-MIT` is one, `LicensesActivity.kt`
# and `res/layout/notice.xml` are not. Code and bundled files are sorted before this is asked.
_DOCS = re.compile(r"(?:^|/)(?:LICEN[SC]E|NOTICE|CHANGELOG|CODEOWNERS|AUTHORS|CONTRIBUTING)"
                   r"(?:[-.][\w.-]*)?$|(?:^|/)\.editorconfig$|(?i:(?:^|/)docs?/|"
                   r"\.(?:md|mdx|txt|rst)$)")
# folders whose files ship inside the app: a text file or a picture there is on screen
_BUNDLED = re.compile(r"(?:^|/)(?:res|assets|[^/]+\.xcassets|[^/]+\.lproj)/", re.I)
_CI = re.compile(r"(?:^|/)(?:\.github|\.circleci|\.gitlab|\.buildkite|fastlane|\.husky|"
                 r"\.vscode|\.idea)/|(?:^|/)\.gitlab-ci\.yml$|(?:^|/)\.git[a-z]+$")
_BUILD_TOOLING = re.compile(
    r"(?:^|/)(?:gradle/wrapper/|gradlew(?:\.bat)?$|"
    r"settings\.gradle(?:\.kts)?$|\.swiftlint\.yml$|\.swiftformat$|\.eslintrc|\.prettierrc|"
    r"tsconfig[\w.]*\.json$|babel\.config\.js$|metro\.config\.js$|jest\.config\.[jt]s$|"
    r"Dangerfile|Gemfile(?:\.lock)?$|Makefile$)|^(?:lint|scripts?|tools?)/")
_SNAPSHOT = re.compile(r"(?:^|/)(?:screenshots?|__snapshots__|__Snapshots__|snapshots?)/"
                       r".*\.(?:png|jpe?g|webp)$", re.I)
_DEPENDENCY = re.compile(
    r"(?:^|/)(?:libs\.versions\.toml|Package\.resolved|Package\.swift|Podfile(?:\.lock)?|"
    r"package\.json|yarn\.lock|pnpm-lock\.yaml|package-lock\.json|bun\.lockb?|"
    r"pubspec\.(?:yaml|lock)|Cartfile(?:\.resolved)?|gradle\.properties)$|\.pbxproj$|"
    r"\.gradle(?:\.kts)?$|(?:^|/)patches/")
# the build's own code: it sets versions and flags for every module, so it is never "tooling"
_BUILD_LOGIC = re.compile(r"(?:^|/)(?:buildSrc|build-logic)/")
_RESOURCE = re.compile(
    r"(?:^|/)res/[\w-]+/[^/]+$|\.(?:xcstrings|strings|stringsdict|xcassets|arb|po)$|"
    r"\.xcassets/|(?:^|/)(?:assets|locales?|l10n|i18n|fonts)/|"
    r"\.(?:png|jpe?g|webp|svg|gif|ttf|otf|lottie)$|\.(?:storyboard|xib)$", re.I)


# what an app declares about itself outside its code: theme, orientation, first screen
_MANIFEST = re.compile(r"(?:^|/)(?:AndroidManifest\.xml|Info\.plist|app\.json|"
                       r"app\.config\.[jt]s)$")
# code an app can be written in. A changed file of one of these that the finder does not
# read for this app (Java in a Kotlin app, native code in a React Native app) may change a
# screen: it is never filed as "cannot matter".
_SOURCE = re.compile(r"\.(?:kt|java|swift|m|mm|h|hpp|c|cc|cpp|dart|jsx?|tsx?|mjs|cjs|cs)$")


def bucket(path: str, code_exts: tuple[str, ...]) -> tuple[Bucket, str]:
    """Where a changed file belongs, and why, in words for the report. A file is told by
    what it is before where it sits: code is code whatever its name or folder says."""
    bundled = _BUNDLED.search(path) is not None
    if _SNAPSHOT.search(path) and not bundled:
        return Bucket.SNAPSHOT, "screenshot test image"
    if _CI.search(path):
        return Bucket.IGNORED, "CI or editor settings"
    if _BUILD_TOOLING.search(path):
        return Bucket.IGNORED, "build tooling"
    if _BUILD_LOGIC.search(path):
        return Bucket.DEPENDENCY, "dependency or build file"
    if path.endswith(code_exts):
        if scan.skipped(path):
            return Bucket.IGNORED, "tests or tooling"
        return Bucket.CODE, ""
    source = _SOURCE.search(path) is not None
    if _DOCS.search(path) and not source and not bundled:
        return Bucket.IGNORED, "documentation"
    if scan.skipped(path):
        return Bucket.IGNORED, "tests or tooling"
    if _DEPENDENCY.search(path):
        return Bucket.DEPENDENCY, "dependency or build file"
    if _RESOURCE.search(path):
        return Bucket.RESOURCE, "strings, images or layout"
    if _MANIFEST.search(path):
        return Bucket.RESOURCE, "the app's manifest"
    if source:
        return Bucket.UNREAD, "code thennow does not read for this app"
    return Bucket.IGNORED, "not part of the app's screens"


# A line that starts with `*` is the middle of a block comment, or the second line of a
# sum (`* 2`). It is taken for a comment only when it reads like one: more than one word,
# and no code at its end.
_COMMENT = re.compile(r"^\s*(?://|/\*|\*/|\*\s*$|\*\s+(?!\S+\s*$)(?!.*[;{}=(,]\s*$))")
_HEADER = re.compile(r"^\s*(?:import\b|package\b|@file:|export\s+type\b|import\s+type\b|"
                     r"#\s*(?:import|include)\b|@import\b)")
# what names a view for tests and nothing else
_TEST_NAME = re.compile(r"""\.?testTag\([^()]*\)|\.accessibilityIdentifier\([^()]*\)|"""
                        r"""\btestID=(?:\{[^{}]*\}|"[^"]*"|'[^']*')""")


_QUOTE = re.compile(r"""["'`]""")


def invisible(removed: list[str], added: list[str]) -> bool:
    """Do the changed lines of a code file leave what it draws the same: only comments,
    blank lines, test names or the order of its imports differ? An import that comes or
    goes is asked about apart (`imports`)."""
    return _seen(removed) == _seen(added)


def draws(line: str) -> bool:
    """Is this a line of code proper: not blank, a comment, an import or a package line?"""
    return bool(line.strip()) and not _COMMENT.match(line) and not _HEADER.match(line)


def _seen(lines: list[str]) -> list[str]:
    """The lines as code: spaces count only inside words on screen (`"Sign  in"`)."""
    return [_TEST_NAME.sub("<test name>", line.strip() if _QUOTE.search(line)
                           else " ".join(line.split())) for line in lines if draws(line)]


_JS_IMPORT = re.compile(r"import\s+(.+?)\s+from\s+['\"]([^'\"]*)")
_DOTTED_IMPORT = re.compile(r"import\s+(\w+(?:\.\w+)+)(?:\s+as\s+(\w+))?$")
_TYPES_ONLY = re.compile(r"(?:import|export)\s+type\b|package\b|@file:")


def imports(removed: list[str], added: list[str]) -> tuple[set[str], bool]:
    """The imports that came or went between two sets of changed lines: the names that now
    mean something else in the file, and whether an import changed that cannot be followed
    by name (a wildcard, a whole file or module, as in Dart and Swift). An import that only
    moved, or a name still brought in from the same place, is not one.

    A swapped import changes what a name means (`material.Button` to `material3.Button`)
    with no other line changed, so the code that uses the name counts as changed."""
    def lines(of: list[str]) -> set[str]:
        return {" ".join(line.split("//")[0].split()).rstrip(";")
                for line in of if _HEADER.match(line)}

    before, after = lines(removed), lines(added)
    was: dict[str, str] = {}
    now: dict[str, str] = {}
    blind = False
    for gone_or_new, names in ((before - after, was), (after - before, now)):
        for line in gone_or_new:
            if _TYPES_ONLY.match(line):
                continue
            found = _import_names(line)
            if found is None:
                blind = True
            else:
                names.update(found)
    return {n for n in was.keys() | now.keys() if was.get(n) != now.get(n)}, blind


def _import_names(line: str) -> dict[str, str] | None:
    """The names an import line brings in, each with where it comes from."""
    js = _JS_IMPORT.match(line)
    if js:
        names = {}
        for part in re.split(r"[{},]", js.group(1)):
            said = part.split()
            if said and said[0] != "type":
                names[said[-1]] = f"{js.group(2)}:{said[0]}"   # `B as C` is C, from B
        return names
    dotted = _DOTTED_IMPORT.match(line)
    if dotted:
        return {dotted.group(2) or dotted.group(1).rpartition(".")[2]: dotted.group(1)}
    return None

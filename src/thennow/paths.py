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


_DOCS = re.compile(r"(?:^|/)(?:docs?/|LICENSE|NOTICE|CHANGELOG|CODEOWNERS|\.editorconfig)"
                   r"|\.(?:md|mdx|txt|rst)$", re.I)
_CI = re.compile(r"(?:^|/)(?:\.github|\.circleci|\.gitlab|\.buildkite|fastlane|\.husky|"
                 r"\.vscode|\.idea)/|(?:^|/)\.gitlab-ci\.yml$|(?:^|/)\.git[a-z]+$")
_BUILD_TOOLING = re.compile(
    r"(?:^|/)(?:gradle/wrapper/|gradlew(?:\.bat)?$|gradle\.properties$|build-logic/|buildSrc/|"
    r"settings\.gradle(?:\.kts)?$|\.swiftlint\.yml$|\.swiftformat$|\.eslintrc|\.prettierrc|"
    r"tsconfig[\w.]*\.json$|babel\.config\.js$|metro\.config\.js$|jest\.config\.[jt]s$|"
    r"Dangerfile|Gemfile(?:\.lock)?$|Makefile$)|^(?:lint|scripts?|tools?)/")
_SNAPSHOT = re.compile(r"(?:^|/)(?:screenshots?|__snapshots__|__Snapshots__|snapshots?)/"
                       r".*\.(?:png|jpe?g|webp)$", re.I)
_DEPENDENCY = re.compile(
    r"(?:^|/)(?:libs\.versions\.toml|Package\.resolved|Package\.swift|Podfile(?:\.lock)?|"
    r"package\.json|yarn\.lock|pnpm-lock\.yaml|package-lock\.json|bun\.lockb?|"
    r"pubspec\.(?:yaml|lock)|Cartfile(?:\.resolved)?)$|\.pbxproj$|\.gradle(?:\.kts)?$|"
    r"(?:^|/)patches/")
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
    """Where a changed file belongs, and why, in words for the report."""
    if _SNAPSHOT.search(path):
        return Bucket.SNAPSHOT, "screenshot test image"
    if _DOCS.search(path):
        return Bucket.IGNORED, "documentation"
    if _CI.search(path):
        return Bucket.IGNORED, "CI or editor settings"
    if _BUILD_TOOLING.search(path):
        return Bucket.IGNORED, "build tooling"
    if path.endswith(code_exts):
        if scan.skipped(path):
            return Bucket.IGNORED, "tests or tooling"
        return Bucket.CODE, ""
    if scan.skipped(path):
        return Bucket.IGNORED, "tests or tooling"
    if _DEPENDENCY.search(path):
        return Bucket.DEPENDENCY, "dependency or build file"
    if _RESOURCE.search(path):
        return Bucket.RESOURCE, "strings, images or layout"
    if _MANIFEST.search(path):
        return Bucket.RESOURCE, "the app's manifest"
    if _SOURCE.search(path):
        return Bucket.UNREAD, "code thennow does not read for this app"
    return Bucket.IGNORED, "not part of the app's screens"


_COMMENT = re.compile(r"^\s*(?://|/\*|\*|\*/)")
_HEADER = re.compile(r"^\s*(?:import\b|package\b|@file:|export\s+type\b|import\s+type\b)")
# what names a view for tests and nothing else
_TEST_NAME = re.compile(r"""\.?testTag\([^()]*\)|\.accessibilityIdentifier\([^()]*\)|"""
                        r"""\btestID=(?:\{[^{}]*\}|"[^"]*"|'[^']*')""")


def invisible(removed: list[str], added: list[str]) -> bool:
    """Do the changed lines of a code file leave what it draws the same: only comments,
    imports, blank lines or test names differ?"""
    return _seen(removed) == _seen(added)


def _seen(lines: list[str]) -> list[str]:
    kept = []
    for line in lines:
        if not line.strip() or _COMMENT.match(line) or _HEADER.match(line):
            continue
        kept.append(_TEST_NAME.sub("<test name>", " ".join(line.split())))
    return kept

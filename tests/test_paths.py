import pytest

from thennow.paths import Bucket, bucket, imports, invisible

KT = (".kt",)


@pytest.mark.parametrize(("path", "expected"), [
    ("feature/foryou/src/main/kotlin/ForYouScreen.kt", Bucket.CODE),
    ("feature/foryou/src/test/kotlin/ForYouScreenTest.kt", Bucket.IGNORED),
    ("README.md", Bucket.IGNORED),
    ("docs/guide.html", Bucket.IGNORED),
    (".github/workflows/build.yml", Bucket.IGNORED),
    ("gradle/wrapper/gradle-wrapper.properties", Bucket.IGNORED),
    ("LICENSE-MIT", Bucket.IGNORED),
    ("docs/logo.png", Bucket.IGNORED),
    ("docs/Sample.kt", Bucket.IGNORED),
    # the build's own code sets versions and flags: a visible change is possible
    ("build-logic/convention/build.gradle.kts", Bucket.DEPENDENCY),
    ("buildSrc/src/main/kotlin/Versions.kt", Bucket.DEPENDENCY),
    ("gradle.properties", Bucket.DEPENDENCY),
    ("scripts/release.sh", Bucket.IGNORED),
    ("gradle/libs.versions.toml", Bucket.DEPENDENCY),
    ("app/build.gradle.kts", Bucket.DEPENDENCY),
    ("app/src/main/res/values/strings.xml", Bucket.RESOURCE),
    ("app/src/main/res/drawable/ic_star.xml", Bucket.RESOURCE),
    ("app/src/test/screenshots/ForYou_phone.png", Bucket.SNAPSHOT),
])
def test_bucket(path: str, expected: Bucket) -> None:
    assert bucket(path, KT)[0] is expected


@pytest.mark.parametrize(("path", "exts", "expected"), [
    # code is code, whatever its name or folder says
    ("app/src/main/java/com/acme/LicensesActivity.kt", KT, Bucket.CODE),
    ("src/screens/NoticeScreen.tsx", (".tsx",), Bucket.CODE),
    ("lib/docs/docs_screen.dart", (".dart",), Bucket.CODE),
    ("app/src/main/java/com/acme/LicensesActivity.java", KT, Bucket.UNREAD),
    # so is what ships inside the app
    ("app/src/main/res/layout/notice.xml", KT, Bucket.RESOURCE),
    ("assets/changelog.md", (".dart",), Bucket.RESOURCE),
    ("assets/screenshots/onboarding.png", (".dart",), Bucket.RESOURCE),
])
def test_a_name_like_docs_does_not_hide_the_app(path: str, exts: tuple[str, ...],
                                               expected: Bucket) -> None:
    assert bucket(path, exts)[0] is expected


def test_tools_folder_only_at_the_top() -> None:
    assert bucket("tools/gen.kt", KT)[0] is Bucket.IGNORED
    assert bucket("app/src/main/kotlin/tools/Gen.kt", KT)[0] is Bucket.CODE


@pytest.mark.parametrize(("removed", "added"), [
    (["// old note"], ["// new note"]),
    (["import a.B"], ["import a.C"]),
    (["", "  "], []),
    (['Modifier.testTag("old")'], ['Modifier.testTag("new")']),
    ([".accessibilityIdentifier(\"a\")"], [".accessibilityIdentifier(\"b\")"]),
    (["<View testID=\"a\" />"], ["<View testID=\"b\" />"]),
])
def test_invisible(removed: list[str], added: list[str]) -> None:
    assert invisible(removed, added)


def test_real_change_is_not_invisible() -> None:
    assert not invisible(["Text(\"Hello\")"], ["Text(\"Hi\")"])
    assert not invisible(['Text("Sign  in")'], ['Text("Sign in")'])     # spaces on screen
    assert not invisible(["    * 2"], ["    * 3"])                       # a sum, not a comment
    assert invisible(["     * Shows the feed."], ["     * Shows the whole feed."])
    assert not invisible(['Modifier.testTag("a").padding(4.dp)'],
                         ['Modifier.testTag("a").padding(8.dp)'])


def test_an_import_that_comes_or_goes_names_what_it_brings() -> None:
    swap = imports(["import androidx.compose.material.Button"],
                   ["import androidx.compose.material3.Button"])
    assert swap == ({"Button"}, False)
    assert imports(["import a.B", "import a.C"], ["import a.C", "import a.B"]) == (set(), False)
    assert imports(["import { Button } from 'react-native';"],
                   ["import { BigButton as Button, type Size } from './ui';"])[0] == {"Button"}
    assert imports([], ["import type { Props } from './types';"]) == (set(), False)
    # a name still brought in from the same place has not changed its meaning
    assert imports(["import React from 'react';"],
                   ["import React, { useState } from 'react';"]) == ({"useState"}, False)


@pytest.mark.parametrize("line", ["import 'package:app/widgets.dart';", "import UIKit",
                                  "import com.acme.ui.*", "import './polyfill';"])
def test_an_import_with_no_name_to_follow_is_said(line: str) -> None:
    assert imports([], [line]) == (set(), True)

import pytest

from thennow.paths import Bucket, bucket, invisible

KT = (".kt",)


@pytest.mark.parametrize(("path", "expected"), [
    ("feature/foryou/src/main/kotlin/ForYouScreen.kt", Bucket.CODE),
    ("feature/foryou/src/test/kotlin/ForYouScreenTest.kt", Bucket.IGNORED),
    ("README.md", Bucket.IGNORED),
    ("docs/guide.html", Bucket.IGNORED),
    (".github/workflows/build.yml", Bucket.IGNORED),
    ("gradle/wrapper/gradle-wrapper.properties", Bucket.IGNORED),
    ("build-logic/convention/build.gradle.kts", Bucket.IGNORED),
    ("scripts/release.sh", Bucket.IGNORED),
    ("gradle/libs.versions.toml", Bucket.DEPENDENCY),
    ("app/build.gradle.kts", Bucket.DEPENDENCY),
    ("app/src/main/res/values/strings.xml", Bucket.RESOURCE),
    ("app/src/main/res/drawable/ic_star.xml", Bucket.RESOURCE),
    ("app/src/test/screenshots/ForYou_phone.png", Bucket.SNAPSHOT),
])
def test_bucket(path: str, expected: Bucket) -> None:
    assert bucket(path, KT)[0] is expected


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
    assert not invisible(['Modifier.testTag("a").padding(4.dp)'],
                         ['Modifier.testTag("a").padding(8.dp)'])

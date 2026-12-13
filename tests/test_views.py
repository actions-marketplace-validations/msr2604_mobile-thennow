"""Android Views: changed resources lead to the code that uses them, and the build picks a
flavor that exists."""

from pathlib import Path

from thennow import resources
from thennow.build import gradle
from thennow.device.android import launcher
from thennow.gitio import FileChange
from thennow.reach import still
from thennow.resources import Resource


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


RES = "app/src/main/res"
CODE = "app/src/main/java/org/x"


def test_a_changed_layout_reaches_code_through_binding_and_include(tmp_path: Path) -> None:
    write(tmp_path, {
        f"{RES}/layout/fragment_recent.xml": "<LinearLayout/>",
        f"{RES}/layout/fragment_search.xml":
            '<FrameLayout><include layout="@layout/fragment_recent"/></FrameLayout>',
        f"{CODE}/SearchFragment.kt":
            "class SearchFragment {\n  val b = FragmentSearchBinding.inflate(i)\n}\n",
        f"{CODE}/Other.kt": "class Other {\n  val id = R.layout.fragment_recent\n}\n",
        f"{CODE}/Unrelated.kt": "class Unrelated { val b = FragmentRecentlyBinding() }\n",
    })
    found = resources.uses(tmp_path, [FileChange(f"{RES}/layout/fragment_recent.xml")], (".kt",))
    assert {(c.path, tuple(c.lines)) for c in found.changes} == {
        (f"{CODE}/Other.kt", (2,)), (f"{CODE}/SearchFragment.kt", (2,))}


def test_a_changed_string_counts_but_a_translation_does_not() -> None:
    line = '    <string name="search_hint">Search Wikipedia</string>'
    change = FileChange(f"{RES}/values/strings.xml", removed=[line], added=[line + " "])
    assert resources.changed(change) == [Resource("string", "search_hint")]
    assert resources.changed(FileChange(f"{RES}/values-fr/strings.xml", added=[line])) == []
    assert resources.changed(FileChange(f"{RES}/layout-land/a.xml")) == [Resource("layout", "a")]
    assert resources.changed(FileChange(f"{RES}/drawable-night/ic.xml")) == [
        Resource("drawable", "ic")]


def test_a_dimen_reaches_code_through_a_style(tmp_path: Path) -> None:
    write(tmp_path, {
        f"{RES}/values/styles.xml":
            '<style name="Card.Title">\n<item name="x">@dimen/gap</item>\n</style>',
        f"{CODE}/Card.kt": "class Card {\n  fun s() = R.style.Card_Title\n}\n",
    })
    change = FileChange(f"{RES}/values/dimens.xml", added=['<dimen name="gap">8dp</dimen>'])
    found = resources.uses(tmp_path, [change], (".kt",))
    assert [c.path for c in found.changes] == [f"{CODE}/Card.kt"]


def test_the_build_uses_the_default_flavor_when_there_is_no_demo(tmp_path: Path) -> None:
    write(tmp_path, {"app/build.gradle": """
android {
    productFlavors {
        prod {
            versionName 'r'
        }
        dev {
            isDefault = true
        }
    }
}"""})
    assert gradle.variant(tmp_path, ":app") == "devDebug"
    assert gradle.flavors('productFlavors {\n create("a") {\n }\n register("b") {\n }\n}') == (
        ["a", "b"], "")
    write(tmp_path, {"app/build.gradle": "android { }"})
    assert gradle.variant(tmp_path, ":app") == "debug"


def test_the_launch_skips_a_debug_tool_launcher() -> None:
    listing = """2 activities found:
  Activity #0:
    org.x.dev/leakcanary.internal.activity.LeakLauncherActivity
  Activity #1:
    org.x.dev/org.x.main.MainActivity
"""
    assert launcher("org.x.dev", listing) == "org.x.dev/org.x.main.MainActivity"
    assert launcher("org.x.dev", "No activities found") == ""


def test_screens_are_still_when_equal_and_not_when_unreadable() -> None:
    assert still(b"x", b"x")
    assert not still(b"x", b"y")

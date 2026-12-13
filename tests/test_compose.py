"""A small Navigation 3 app in Compose."""

from pathlib import Path

from conftest import Write, change
from thennow.finder import find
from thennow.graph import CodeGraph
from thennow.lang import kotlin
from thennow.report import PrClass

FILES = {
    "app/src/main/kotlin/com/x/app/MainActivity.kt": """\
package com.x.app

import com.x.feed.FeedScreen
import com.x.feed.FeedKey
import com.x.settings.SettingsScreen
import com.x.settings.SettingsKey

class MainActivity : ComponentActivity() {
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        setContent { AppShell() }
    }
}

@Composable
fun AppShell() {
    Scaffold(topBar = { TopBar() }) {
        NavDisplay(
            entryProvider = entryProvider {
                entry<FeedKey> { FeedScreen() }
                entry<SettingsKey> { SettingsScreen() }
            },
        )
    }
}

@Composable
fun TopBar() {
    Text("App")
}
""",
    "feature/feed/src/main/kotlin/com/x/feed/FeedScreen.kt": """\
package com.x.feed

import com.x.ui.Card

object FeedKey

@Composable
fun FeedScreen() {
    Column {
        Card(title = "one")
        Text("Feed")
    }
}

@Preview
@Composable
private fun FeedPreview() {
    FeedScreen()
}
""",
    "feature/settings/src/main/kotlin/com/x/settings/SettingsScreen.kt": """\
package com.x.settings

object SettingsKey

@Composable
fun SettingsScreen() {
    Text("Settings")
    Card()
}

@Composable
private fun Card() {
    Text("A settings card, not the shared one")
}
""",
    "core/ui/src/main/kotlin/com/x/ui/Card.kt": """\
package com.x.ui

@Composable
fun Card(title: String) {
    Text(title)
}

@Preview
@Composable
fun CardPreview() {
    Card("preview")
}
""",
}


def _find(root: Path, rel: str, needle: str) -> tuple[PrClass, list[str], bool]:
    report = find(root, [change(root, rel, needle)], "android", "native-compose")
    return report.pr_class, [p.name for p in report.picks], bool(report.shell)


def test_screen_change_is_direct(app: Write) -> None:
    root = app(FILES)
    cls, picks, _ = _find(root, "feature/feed/src/main/kotlin/com/x/feed/FeedScreen.kt",
                          'Text("Feed")')
    assert cls is PrClass.DIRECT
    assert picks == ["FeedKey"]


def test_shared_component_reaches_only_its_importers(app: Write) -> None:
    root = app(FILES)
    cls, picks, _ = _find(root, "core/ui/src/main/kotlin/com/x/ui/Card.kt", "Text(title)")
    assert cls is PrClass.SHARED
    assert picks == ["FeedKey"]          # the private Card in settings is another function


def test_shell_change(app: Write) -> None:
    root = app(FILES)
    cls, picks, shell = _find(root, "app/src/main/kotlin/com/x/app/MainActivity.kt",
                              'Text("App")')
    assert cls is PrClass.SHELL
    assert picks == []
    assert shell


def test_preview_only_change_is_skipped(app: Write) -> None:
    root = app(FILES)
    cls, picks, _ = _find(root, "core/ui/src/main/kotlin/com/x/ui/Card.kt", 'Card("preview")')
    assert cls is PrClass.NONE
    assert picks == []


def test_reader_marks_previews_and_ui(app: Write) -> None:
    root = app(FILES)
    graph = CodeGraph()
    kotlin.read(root, graph)
    graph.seal()
    by_name = {d.name: d for ds in graph.decls.values() for d in ds if not d.private}
    assert by_name["CardPreview"].preview
    assert by_name["FeedScreen"].ui
    assert not by_name["FeedKey"].ui
    assert by_name["AppShell"].host
    assert by_name["MainActivity"].host

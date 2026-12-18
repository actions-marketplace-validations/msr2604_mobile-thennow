"""The words a screen shows, read the same way for every toolkit."""

import pytest

from conftest import Write
from thennow import words

# the same screen, "Saved": one text from a string file, one written in the code
APPS = {
    "android": {
        "app/src/main/res/values/strings.xml":
            '<resources><string name="saved_empty">No saved updates</string></resources>',
        "app/src/main/kotlin/SavedScreen.kt":
            'Text(stringResource(R.string.saved_empty))\nText("Browse topics")\n',
    },
    "flutter": {
        "lib/l10n/app_en.arb": '{"savedEmpty": "No saved updates", "@savedEmpty": {}}',
        "lib/src/view/saved_screen.dart":
            "Text(AppLocalizations.of(context)!.savedEmpty);\nText('Browse topics');\n",
    },
    "react native": {
        "loc/en.json": '{"saved": {"empty": "No saved updates"}}',
        "screen/saved-screen.tsx":
            "<Text>{loc.saved.empty}</Text>\n<Text>Browse topics</Text>\n",
    },
    "react native, by key": {
        "src/locales/en/common.json": '{"saved": {"empty": "No saved updates"}}',
        "src/Saved.jsx": "<Text>{t('saved.empty')}</Text>\n<Text>{'Browse topics'}</Text>\n",
    },
    "ios strings": {
        "App/en.lproj/Localizable.strings": '/* none */\n"saved-empty" = "No saved updates";\n',
        "App/SavedView.swift":
            'Text(NSLocalizedString("saved-empty", comment: ""))\nText("Browse topics")\n',
    },
    "ios catalog": {
        "App/Localizable.xcstrings":
            '{"strings": {"saved.empty": {"localizations": {"en": {"stringUnit": '
            '{"value": "No saved updates"}}}}}}',
        "App/SavedView.swift": 'Text("saved.empty")\nText("Browse topics")\n',
    },
}


@pytest.mark.parametrize("toolkit", APPS)
def test_every_toolkit_gives_the_explorer_the_same_words(app: Write, toolkit: str) -> None:
    root = app(APPS[toolkit])
    files = words.files_named(root, "SavedScreen")
    assert len(files) == 1
    assert words.shown(root, files) == ["No saved updates", "Browse topics"]


def test_ids_paths_comments_and_formats_are_not_words(app: Write) -> None:
    root = app({"Saved.kt": '// Tapped "Another article"\n/* "AS IS" basis */\n'
                            'val a = "screen_key"; val b = "https://x.org/a b"; val c = ", at:"\n'
                            'val d = "app.name here"; Text("Really shown")\n'})
    assert words.shown(root, ["Saved.kt"]) == ["Really shown"]


def test_a_member_named_like_a_key_is_not_a_string(app: Write) -> None:
    root = app({"l10n/app_en.arb": '{"title": "Wrong", "name": "Right"}',
                "saved.dart": "x = article.title; y = context.l10n.name;"})
    assert words.shown(root, ["saved.dart"]) == ["Right"]


def test_only_english_and_the_projects_own_files_are_read(app: Write) -> None:
    root = app({"lib/l10n/app_fr.arb": '{"a": "Non"}', "lib/l10n/app_en.arb": '{"b": "Yes"}',
                "node_modules/x/locales/en.json": '{"c": "No"}',
                "lib/l10n/intl_en.arb": "not json", "data/en.json": '{"d": "No"}'})
    assert words.table(root) == {"b": "Yes"}


def test_a_link_out_of_the_project_is_not_read(app: Write) -> None:
    root = app({"secret.txt": 'Text("My private words")', "repo/Other.kt": ""})
    (root / "repo/Saved.kt").symlink_to(root / "secret.txt")
    assert words.shown(root / "repo", ["Saved.kt"]) == []
    assert words.files_named(root / "repo", "SavedScreen") == []


def test_a_path_that_leads_out_of_the_project_is_not_read(app: Write) -> None:
    """The file of a screen may be named by Claude, which read a stranger's change."""
    root = app({"secret.kt": 'Text("My private words")',
                "repo/Saved.kt": 'Text("No saved updates")'})
    out = str(root / "secret.kt")
    assert words.shown(root / "repo", ["../secret.kt", out, "Saved.kt"]) == ["No saved updates"]


def test_the_nearest_file_names_come_first_and_tests_never(app: Write) -> None:
    root = app({"a/SavedBaselineProfile.kt": "", "b/SavedScreen.kt": "", "c/Saved.kt": "",
                "app/src/test/java/com/x/SavedTest.kt": "", "d/Other.kt": ""})
    assert words.files_named(root, "SavedNavKey") == [
        "c/Saved.kt", "b/SavedScreen.kt", "a/SavedBaselineProfile.kt"]
    assert words.files_named(root, "IdKey") == []          # too short to mean anything

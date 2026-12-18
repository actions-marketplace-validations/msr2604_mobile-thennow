"""Changes that once got a wrong answer from the finder with no warning."""

from pathlib import Path

import test_compose
import test_swiftui
from conftest import Write, change
from thennow.finder import BLIND_IMPORT, _tell_apart, find, worth_reading
from thennow.gitio import FileChange
from thennow.report import Pick, PrClass

SETTINGS = "feature/settings/src/main/kotlin/com/x/settings/SettingsScreen.kt"
FEED = "feature/feed/src/main/kotlin/com/x/feed/FeedScreen.kt"


def test_a_screen_in_a_file_named_like_docs_is_found(app: Write) -> None:
    files = dict(test_compose.FILES)
    licenses = "feature/settings/src/main/kotlin/com/x/settings/LicensesScreen.kt"
    files[licenses] = files.pop(SETTINGS).replace("SettingsScreen", "LicensesScreen")
    main = "app/src/main/kotlin/com/x/app/MainActivity.kt"
    files[main] = files[main].replace("SettingsScreen", "LicensesScreen")
    root = app(files)
    report = find(root, [change(root, licenses, 'Text("Settings")')], "android",
                  "native-compose")
    assert (report.pr_class, [p.name for p in report.picks]) == (PrClass.DIRECT, ["SettingsKey"])


def test_a_swapped_import_changes_the_code_that_uses_the_name(app: Write) -> None:
    root = app(test_compose.FILES)
    swap = FileChange(FEED, "M", [3], ["import com.x.ui.Card"], ["import com.x.other.Card"])
    report = find(root, [swap], "android", "native-compose")
    assert (report.pr_class, [p.name for p in report.picks]) == (PrClass.DIRECT, ["FeedKey"])


def test_an_import_nothing_uses_is_still_quiet(app: Write) -> None:
    root = app(test_compose.FILES)
    unused = FileChange(FEED, "M", [], ["import com.x.ui.Unused"], [])
    report = find(root, [unused], "android", "native-compose")
    assert report.pr_class is PrClass.NONE
    assert not worth_reading(report)


def test_an_import_that_cannot_be_followed_is_read_by_claude(app: Write) -> None:
    root = app(test_swiftui.FILES)
    module = FileChange("Features/FeedView.swift", "M", [1], ["import SwiftUI"],
                        ["import FancyUI"])
    report = find(root, [module], "ios", "swiftui")
    assert [s["why"] for s in report.skipped] == [BLIND_IMPORT]
    assert worth_reading(report)


def test_a_change_outside_the_apps_folder_is_not_no_change(app: Write) -> None:
    files = {f"apps/mobile/{path}": text for path, text in test_compose.FILES.items()}
    files["packages/ui/Banner.kt"] = "fun banner() = 1\n"
    files["README.md"] = "words\n"
    root = app(files)
    changes = [FileChange("packages/ui/Banner.kt", "M", [1], ["fun banner() = 0"],
                          ["fun banner() = 1"]),
               FileChange("README.md", "M", [1], ["word"], ["words"])]
    report = find(root, changes, "android", "native-compose", "apps/mobile")
    assert report.picks == []
    assert report.unjudged == ["changed files outside the app's folder, which the app may "
                               "use: Banner.kt"]
    assert worth_reading(report)
    docs_only = find(root, changes[1:], "android", "native-compose", "apps/mobile")
    assert docs_only.unjudged == []
    assert not worth_reading(docs_only)


def _swift(app: Write, more: dict[str, str]) -> Path:
    return app({**test_swiftui.FILES, **more})


def test_an_extension_in_its_own_file_leads_to_its_own_screen(app: Write) -> None:
    extension = """\
import SwiftUI

extension SettingsView {
  var footer: some View {
    Text("Version 1")
  }
}
"""
    root = _swift(app, {"Features/SettingsView+Footer.swift": extension})
    report = find(root, [change(root, "Features/SettingsView+Footer.swift", "Version 1")],
                  "ios", "swiftui")
    assert [p.name for p in report.picks] == ["SettingsView"]


def test_a_base_screen_names_the_screens_built_on_it(app: Write) -> None:
    base = """\
import UIKit

class BaseViewController: UIViewController {
  override func viewDidLoad() {
    view.backgroundColor = .white
  }
}
"""
    home = """\
import UIKit

class HomeViewController: BaseViewController {
  func open() {
    navigationController?.pushViewController(DetailViewController(), animated: true)
  }
}
"""
    detail = """\
import UIKit

class DetailViewController: BaseViewController {
  override func viewDidLoad() {
    super.viewDidLoad()
    title = "Detail"
  }
}
"""
    delegate = """\
import UIKit

@main
class AppDelegate: UIResponder, UIApplicationDelegate {
  var window: UIWindow?
  func application(_ application: UIApplication) -> Bool {
    window?.rootViewController = UINavigationController(rootViewController: HomeViewController())
    return true
  }
}
"""
    root = app({"App/BaseViewController.swift": base, "App/HomeViewController.swift": home,
                "App/DetailViewController.swift": detail, "App/AppDelegate.swift": delegate})
    report = find(root, [change(root, "App/BaseViewController.swift", "backgroundColor")],
                  "ios", "uikit")
    picks = {p.name for p in report.picks}
    assert {"HomeViewController", "DetailViewController"} <= picks


def test_two_screens_with_one_name_are_told_apart() -> None:
    picks = [Pick("Saved", "screen", "direct", 0, "in", f"feature/{where}/Saved.kt", 1, [], [])
             for where in ("articles", "videos")]
    picks.append(Pick("Home", "screen", "direct", 0, "in", "feature/home/Home.kt", 1, [], []))
    _tell_apart(picks)
    assert [p.name for p in picks] == ["Saved (articles)", "Saved (videos)", "Home"]

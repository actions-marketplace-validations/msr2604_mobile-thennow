"""A small SwiftUI app with a tab enum and a sheet router, like Ice Cubes."""

from pathlib import Path

from conftest import Write, change
from thennow.finder import find
from thennow.report import PrClass

FILES = {
    "App/MyApp.swift": """\
import SwiftUI

@main
struct MyApp: App {
  var body: some Scene {
    WindowGroup {
      RootView()
    }
  }
}
""",
    "App/RootView.swift": """\
import SwiftUI

struct RootView: View {
  var body: some View {
    TabView {
      ForEach(Tab.allCases) { tab in tab.content }
    }
    .withSheets()
  }
}
""",
    "App/Tab.swift": """\
import SwiftUI

enum Tab: CaseIterable {
  case feed, settings

  @ViewBuilder
  var content: some View {
    switch self {
    case .feed: FeedView()
    case .settings: SettingsView()
    }
  }
}
""",
    "App/Sheets.swift": """\
import SwiftUI

enum Sheet {
  case share, report, addToList, editProfile
}

extension View {
  func withSheets() -> some View {
    sheet(item: .constant(Sheet?.none)) { sheet in
      switch sheet {
      case .share: ShareView()
      case .report: ReportView()
      case .addToList: AddToListView()
      case .editProfile: EditProfileView()
      }
    }
  }
}
""",
    "Features/FeedView.swift": """\
import SwiftUI

struct FeedView: View {
  var body: some View {
    List { RowView(text: "one") }
  }
}
""",
    "Components/RowView.swift": """\
import SwiftUI

struct RowView: View {
  let text: String
  var body: some View { Text(text) }
}

#Preview {
  RowView(text: "preview")
}
""",
    "Features/SettingsView.swift": """\
import SwiftUI

struct SettingsView: View {
  var body: some View {
    Form { Text("Settings") }
  }
}
""",
    **{f"Features/Sheets/{name}View.swift":
       f'struct {name}View: View {{\n  var body: some View {{ Text("{name}") }}\n}}\n'
       for name in ("Share", "Report", "AddToList", "EditProfile")},
    "Network/Directory.swift": """\
enum Endpoint {
  case suggestions
  func path() -> String {
    switch self {
    case .suggestions: return "suggestions"
    }
  }
}

extension Array where Element == String {
  func suggestions(matching keyword: String) -> Self {
    filter { $0.contains(keyword) }
  }
}
""",
    "Features/SearchView.swift": """\
import SwiftUI

struct SearchView: View {
  var body: some View {
    Text(Endpoint.suggestions.path())
  }
}
""",
}


def _find(root: Path, rel: str, needle: str) -> tuple[PrClass, list[str], bool]:
    report = find(root, [change(root, rel, needle)], "ios", "swiftui")
    return report.pr_class, [p.name for p in report.picks], bool(report.shell)


def test_tab_root_placed_by_an_enum_is_a_screen(app: Write) -> None:
    root = app(FILES)
    cls, picks, _ = _find(root, "Features/SettingsView.swift", 'Text("Settings")')
    assert (cls, picks) == (PrClass.DIRECT, ["SettingsView"])


def test_view_placed_by_a_sheet_router_is_a_screen(app: Write) -> None:
    root = app(FILES)
    cls, picks, _ = _find(root, "Features/Sheets/AddToListView.swift", 'Text("AddToList")')
    assert (cls, picks) == (PrClass.DIRECT, ["AddToListView"])


def test_row_reaches_the_screen_that_embeds_it(app: Write) -> None:
    root = app(FILES)
    cls, picks, _ = _find(root, "Components/RowView.swift", "Text(text)")
    assert (cls, picks) == (PrClass.SHARED, ["FeedView"])


def test_enum_case_does_not_reach_an_extension_member(app: Write) -> None:
    root = app(FILES)
    cls, picks, _ = _find(root, "Network/Directory.swift", "filter {")
    assert picks == []
    assert cls in (PrClass.NONE, PrClass.SHARED)


def test_root_view_is_the_launch_screen(app: Write) -> None:
    # mobile-screen-graph lists the WindowGroup's root as a screen, so a change there
    # records the screen the app opens on.
    root = app(FILES)
    cls, picks, _ = _find(root, "App/RootView.swift", "TabView {")
    assert (cls, picks) == (PrClass.DIRECT, ["RootView"])


def test_preview_only_change_is_skipped(app: Write) -> None:
    root = app(FILES)
    cls, picks, _ = _find(root, "Components/RowView.swift", 'RowView(text: "preview")')
    assert (cls, picks) == (PrClass.NONE, [])

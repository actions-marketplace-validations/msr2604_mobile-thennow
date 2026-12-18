import subprocess
from pathlib import Path

import pytest
from mobile_screen_graph import SetupError

from thennow import surfaces
from thennow.build import flutter
from thennow.graph import CodeGraph, Decl
from thennow.lang import dart
from thennow.run import Recorder


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def _graph(root: Path) -> CodeGraph:
    graph = CodeGraph()
    dart.read(root, graph)
    return graph


def _decl(graph: CodeGraph, name: str) -> Decl:
    return next(d for found in graph.decls.values() for d in found if d.name == name)


def _users(graph: CodeGraph, name: str) -> set[str]:
    return {u.user.name for u in graph.users.get(_decl(graph, name), ())}


APP = {
    "pubspec.yaml": "name: shop\nenvironment:\n  sdk: '>=3.0.0'\n",
    "lib/main.dart": (
        "import 'package:flutter/material.dart';\n"
        "import 'package:shop/router.dart';\n"
        "void main() => runApp(const ShopApp());\n"
        "class ShopApp extends StatelessWidget {\n"
        "  const ShopApp({super.key});\n"
        "  @override\n"
        "  Widget build(BuildContext context) => MaterialApp(home: buildHome());\n"
        "}\n"),
    "lib/router.dart": (
        "export 'screens/cart.dart';\n"
        "import 'screens/cart.dart';\n"
        "final routes = {\n"
        "  '/cart': (c) => const CartScreen(),\n"
        "};\n"
        "Widget buildHome() =>\n"
        "    const CartScreen();\n"),
    "lib/screens/cart.dart": (
        "import 'package:flutter/material.dart';\n"
        "part 'cart_row.dart';\n"
        "class CartScreen extends StatefulWidget {\n"
        "  const CartScreen({super.key});\n"
        "  @override\n"
        "  State<CartScreen> createState() => _CartScreenState();\n"
        "}\n"
        "class _CartScreenState extends State<CartScreen> {\n"
        "  @override\n"
        "  Widget build(BuildContext context) => _Row(label: 'a {');\n"
        "}\n"),
    "lib/screens/cart_row.dart": (
        "part of 'cart.dart';\n"
        "class _Row extends StatelessWidget {\n"
        "  const _Row({required this.label});\n"
        "  final String label;\n"
        "  @override\n"
        "  Widget build(BuildContext context) => Text(label);\n"
        "}\n"),
    "lib/other.dart": (
        "class _Row {}\n"
        "const greeting = 'hi';\n"),
}


def test_top_level_items_and_their_lines(tmp_path: Path) -> None:
    _write(tmp_path, APP)
    graph = _graph(tmp_path)
    names = {d.name for d in graph.decls["lib/router.dart"]}
    assert names == {"routes", "buildHome"}           # the map's lines are not items
    home = _decl(graph, "buildHome")
    assert (home.start, home.end, home.ui) == (6, 7, True)
    assert _decl(graph, "ShopApp").host
    assert _decl(graph, "CartScreen").ui
    assert _decl(graph, "CartScreen").type


def test_names_follow_imports_exports_and_parts(tmp_path: Path) -> None:
    _write(tmp_path, APP)
    graph = _graph(tmp_path)
    assert _users(graph, "CartScreen") == {"routes", "buildHome"}
    assert _users(graph, "buildHome") == {"ShopApp"}              # through package: import
    rows = [d for found in graph.decls.values() for d in found if d.name == "_Row"]
    used = {d.file for d in rows if graph.users.get(d)}
    assert used == {"lib/screens/cart_row.dart"}                  # the part, not other.dart


def test_a_state_does_not_use_its_widget(tmp_path: Path) -> None:
    _write(tmp_path, APP)
    graph = _graph(tmp_path)
    assert "_CartScreenState" not in _users(graph, "CartScreen")
    assert _users(graph, "_CartScreenState") == {"CartScreen"}


def test_flavor_and_entry_point(tmp_path: Path) -> None:
    _write(tmp_path, {
        "android/app/build.gradle": "android {\n  productFlavors {\n    prod {\n    }\n"
                                    "    dev {\n      isDefault = true\n    }\n  }\n}\n",
        "lib/main_dev.dart": "void main() {}\n"})
    assert flutter.flavor(tmp_path) == "dev"
    cmd = flutter.command(tmp_path, "flutter", "dev")
    assert cmd[cmd.index("--flavor") + 1] == "dev"
    assert cmd[cmd.index("-t") + 1] == "lib/main_dev.dart"
    assert "--profile" in cmd


def test_no_flavor(tmp_path: Path) -> None:
    _write(tmp_path, {"android/app/build.gradle": "android {}\n"})
    assert flutter.flavor(tmp_path) == ""
    assert "--flavor" not in flutter.command(tmp_path, "flutter", "")


def test_pinned_version_from_fvm_then_ci(tmp_path: Path) -> None:
    assert flutter.pinned(tmp_path) == ("", "")
    _write(tmp_path, {".github/workflows/ci.yml":
                      "steps:\n  - uses: subosito/flutter-action@v2\n"
                      "    with:\n      flutter-version: \"3.41.5\"\n"})
    assert flutter.pinned(tmp_path) == ("3.41.5", ".github/workflows/ci.yml")
    _write(tmp_path, {".fvmrc": '{"flutter": "3.38.1"}'})
    assert flutter.pinned(tmp_path) == ("3.38.1", ".fvmrc")


def test_a_missing_pinned_version_names_the_install(tmp_path: Path) -> None:
    with pytest.raises(SetupError, match=r"git clone --depth 1 -b 0\.0\.1"):
        flutter.tool("0.0.1", ".fvmrc")


def test_an_exact_pubspec_version_is_a_pin(tmp_path: Path) -> None:
    _write(tmp_path, {"pubspec.yaml": "name: a\nenvironment:\n  sdk: ^3.9.0\n"
                                      "  flutter: 3.50.2\n"})
    assert flutter.pinned(tmp_path) == ("3.50.2", "pubspec.yaml")
    _write(tmp_path, {"pubspec.yaml": "name: a\nenvironment:\n  flutter: '>=3.41.5'\n"})
    assert flutter.pinned(tmp_path) == ("", "")


def test_a_primary_constructor_class_keeps_its_name(tmp_path: Path) -> None:
    _write(tmp_path, {"pubspec.yaml": "name: shop\n", "lib/main.dart":
                      "import 'package:flutter/widgets.dart';\n"
                      "class const Badge({super.key}) extends StatelessWidget {\n"
                      "  Widget build(BuildContext c) => const Text('x');\n}\n"
                      "class const Point(final int x, final int y);\n"})
    graph = _graph(tmp_path)
    assert {d.name for d in graph.decls["lib/main.dart"]} == {"Badge", "Point"}
    assert _decl(graph, "Badge").ui


def test_a_widget_that_builds_its_own_route_is_a_screen(tmp_path: Path) -> None:
    _write(tmp_path, {"pubspec.yaml": "name: shop\n", "lib/settings.dart":
                      "import 'package:flutter/widgets.dart';\n"
                      "class const SettingsScreen({super.key}) extends StatelessWidget {\n"
                      "  static Route<dynamic> buildRoute() {\n"
                      "    return buildScreenRoute(screen: const SettingsScreen());\n  }\n"
                      "  Widget build(BuildContext c) => const Row();\n}\n"
                      "class const Row({super.key}) extends StatelessWidget {\n"
                      "  Widget build(BuildContext c) => const Text('x');\n}\n"})
    graph = _graph(tmp_path)
    screens = {d.name for d in surfaces._routed(graph, tmp_path, set())}
    assert screens == {"SettingsScreen"}


def test_ios_flavor_needs_a_scheme_of_that_name(tmp_path: Path) -> None:
    schemes = "ios/Runner.xcodeproj/xcshareddata/xcschemes"
    _write(tmp_path, {
        "android/app/build.gradle": "android {\n  productFlavors {\n    dev {\n"
                                    "      isDefault = true\n    }\n  }\n}\n",
        f"{schemes}/Runner.xcscheme": ""})
    assert flutter.ios_flavor(tmp_path) == ""
    _write(tmp_path, {f"{schemes}/dev.xcscheme": ""})
    assert flutter.ios_flavor(tmp_path) == "dev"
    cmd = flutter.ios_command(tmp_path, "flutter", "dev")
    assert cmd[2:5] == ["ios", "--simulator", "--debug"]
    assert cmd[cmd.index("--flavor") + 1] == "dev"


def test_a_failed_build_is_tried_once_more_from_clean(tmp_path: Path,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[list[str]] = []

    def run(cmd: list[str], **_k: object) -> subprocess.CompletedProcess[str]:
        ran.append(cmd[1:])
        broken = cmd[1:2] == ["build"] and ["clean"] not in ran
        return subprocess.CompletedProcess(cmd, 1 if broken else 0)

    monkeypatch.setattr(subprocess, "run", run)
    steps = [["flutter", "pub", "get"], ["flutter", "build", "apk"]]
    flutter._run_clean(tmp_path, "flutter", steps, {}, tmp_path / "build.log")
    assert ran == [["pub", "get"], ["build", "apk"], ["clean"], ["pub", "get"], ["build", "apk"]]


def test_build_arguments_reach_flutter_build_and_keep_their_own_cache(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[list[list[str]]] = []
    monkeypatch.setattr(flutter, "pinned", lambda _root: ("", ""))
    monkeypatch.setattr(flutter, "tool", lambda *_a: "flutter")
    monkeypatch.setattr(flutter, "flavor", lambda _root: "")
    monkeypatch.setattr(flutter, "environment", lambda *_a: {})
    monkeypatch.setattr(flutter, "_run_clean", lambda _r, _f, cmds, _e, _l: ran.append(cmds) or 1.0)
    monkeypatch.setattr(flutter.gradle, "apk_in", lambda *_a: None)
    define = "--dart-define=LICHESS_HOST=lichess.org"
    flutter.build(tmp_path, tmp_path, tmp_path / "build.log", [define])
    assert ran[0][1][-1] == define
    repo = tmp_path / "app"
    repo.mkdir()
    plain = Recorder(tmp_path / "home", repo, log=lambda _m: None)
    other = Recorder(tmp_path / "home", repo, log=lambda _m: None, build_args=[define])
    assert plain.build_tag == ""
    assert other.build_tag.startswith("-")

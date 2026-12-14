"""What a walk can arrive at: the app's screens, and the dialogs and sheets it shows.

Screens come from mobile-screen-graph. Two kinds are added here because a change is often
in one of them: Navigation 3 destinations (`entry<Key> { }`), which that package does not
read yet, and dialogs and sheets, which it counts as part of the screen that shows them.

A surface is either a whole declaration (a SwiftUI view, a React Native screen component)
or a site inside one (the block of `composable<Route> { }` in a function that builds the
navigation graph). A site runs to the line before the next site in the same declaration.

A third kind fills gaps in the screen list: a view type that only non-view code names (a tab
enum, a router's switch, a sheet table) is where the UI layer ends, so it is taken as a
screen. Ice Cubes' Settings tab root is one: the router builds it, no view embeds it.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from mobile_screen_graph import SourceMap
from mobile_screen_graph.code import read_code

from thennow.graph import CodeGraph, Decl

SCREEN, DIALOG = "screen", "dialog"
_NAV3_ENTRY = re.compile(r"\bentry\s*<\s*(?:[\w.]+\.)?(\w+)\s*>")
# a Dart member that returns a route: `static Route<void> buildRoute(...)`
_ROUTE_MEMBER = re.compile(r"\b\w*Route\s*(?:<[^<>;{}]*(?:<[^<>;{}]*>[^<>;{}]*)*>)?\s+\w+\s*\(")
_ROUTER = 4               # view types a function must name to count as a router
_DIALOG_NAME = re.compile(r"(?:Dialog|BottomSheet|Sheet|Modal|Popover|Popup)$")


@dataclass(frozen=True, slots=True)
class Surface:
    name: str
    kind: str                  # SCREEN or DIALOG
    file: str
    line: int
    scope: str = "in"          # mobile-screen-graph's scope: in, sign_in, internal...


@dataclass(slots=True)
class Surfaces:
    whole: dict[Decl, list[Surface]] = field(default_factory=dict)
    sites: dict[Decl, list[tuple[int, int, Surface]]] = field(default_factory=dict)
    own: dict[Surface, set[str]] = field(default_factory=dict)   # the files that are its own
    notes: list[str] = field(default_factory=list)

    def at(self, decl: Decl, line: int) -> list[Surface]:
        """The sites of `decl` that hold `line`."""
        return [s for first, last, s in self.sites.get(decl, ()) if first <= line <= last]

    def all(self) -> list[Surface]:
        return list(self.own)


def find(source: SourceMap, graph: CodeGraph, root: Path) -> Surfaces:
    """The surfaces of the app whose code is `graph`, read from `root`."""
    found = Surfaces()
    placed: dict[Decl, list[Surface]] = {}
    names: set[str] = set()
    lost = 0
    for screen in source.screens:
        decl = graph.decl_at(screen.file, screen.line)
        if decl is None:
            lost += 1
            continue
        surface = Surface(screen.name, SCREEN, screen.file, screen.line, screen.scope.value)
        names.add(screen.name)
        if decl.start <= screen.line <= decl.line:
            found.whole.setdefault(decl, []).append(surface)
        else:
            placed.setdefault(decl, []).append(surface)
    if lost:
        found.notes.append(f"{lost} screens sit outside any declaration and cannot be reached "
                           "by the walk")
    for surface, decl in _nav3(graph, root):
        if surface.name not in names:
            names.add(surface.name)
            placed.setdefault(decl, []).append(surface)
    for decl, here in placed.items():
        ordered = sorted(here, key=lambda s: s.line)
        for n, surface in enumerate(ordered):
            last = ordered[n + 1].line - 1 if n + 1 < len(ordered) else decl.end
            found.sites.setdefault(decl, []).append((surface.line, max(last, surface.line),
                                                     surface))
    for decls in graph.decls.values():
        for decl in decls:
            if (decl.ui and not decl.preview and decl not in found.whole
                    and decl not in found.sites and _DIALOG_NAME.search(decl.name)):
                found.whole[decl] = [Surface(decl.name, DIALOG, decl.file, decl.line)]
    for decl in _routed(graph, root, names):
        if decl not in found.whole and decl not in found.sites:
            names.add(decl.name)
            found.whole[decl] = [Surface(decl.name, SCREEN, decl.file, decl.line)]
    for decl in _edges(graph, found, names):
        found.whole[decl] = [Surface(decl.name, SCREEN, decl.file, decl.line)]
    for decl, here in found.whole.items():
        for surface in here:
            found.own.setdefault(surface, set()).add(decl.file)
    for decl, sites in found.sites.items():
        for first, last, surface in sites:
            files = found.own.setdefault(surface, set())
            files.add(decl.file)
            files.update(used.file for used in graph.named_in(decl, first, last))
    return found


def _edges(graph: CodeGraph, found: Surfaces, names: set[str]) -> list[Decl]:
    """View types that only placing code names: no other view embeds them, and no preview
    or host. Placing code is code that draws nothing (a tab enum) or a function that names
    many view types (a sheet router written as a `View` extension). Functions are never
    taken: a Compose `LazyListScope` helper or a SwiftUI modifier is not a screen even when
    only non-view code calls it."""
    routers: dict[Decl, bool] = {}

    def places(user: Decl) -> bool:
        if not user.ui:
            return True
        if user.type:
            return False
        if user not in routers:
            views = {d for d in graph.named_in(user, user.start, user.end) if d.ui and d.type}
            routers[user] = len(views) >= _ROUTER
        return routers[user]

    out = []
    for decls in graph.decls.values():
        for decl in decls:
            if (not decl.ui or not decl.type or decl.preview or decl.host
                    or decl.name in names or decl in found.whole or decl in found.sites):
                continue
            uses = [u for u in graph.users.get(decl, ()) if not u.user.preview]
            if uses and all(places(u.user) and not u.user.host and not found.at(u.user, u.line)
                            for u in uses):
                out.append(decl)
    return out


def _routed(graph: CodeGraph, root: Path, names: set[str]) -> list[Decl]:
    """Dart widgets that build the route that opens them: a member returning a route whose
    body builds the widget itself (`static Route<void> buildRoute() =>
    buildScreenRoute(screen: const SettingsScreen())`). An app's own route helper hides
    the screen from the route reader; the widget's own route still says it is one."""
    out = []
    for file, decls in graph.decls.items():
        if not file.endswith(".dart"):
            continue
        lines: list[str] = []
        for decl in decls:
            if not decl.ui or not decl.type or decl.preview or decl.name in names:
                continue
            if not lines:
                lines = read_code(root / file).split("\n")
            body = "\n".join(lines[decl.line:decl.end])     # past the header line
            if _ROUTE_MEMBER.search(body) and re.search(rf"\b{re.escape(decl.name)}\s*\(", body):
                out.append(decl)
    return out


def _nav3(graph: CodeGraph, root: Path) -> list[tuple[Surface, Decl]]:
    """Navigation 3 destinations: each `entry<Key>` in Kotlin, with the declaration it is
    written in."""
    out = []
    for file in graph.decls:
        if not file.endswith(".kt"):
            continue
        for number, line in enumerate(read_code(root / file).split("\n"), 1):
            for m in _NAV3_ENTRY.finditer(line):
                decl = graph.decl_at(file, number)
                if decl is not None and not decl.preview:
                    out.append((Surface(m.group(1), SCREEN, file, number), decl))
    return out

"""The screen finder: from a diff to the screens worth recording.

It sorts the changed files, walks from each changed declaration to the surfaces that run
it, and ranks what it found. It proposes; it does not judge. Whether a screen really looks
different is for the recording to show.
"""

import re
import tempfile
import time
from pathlib import Path

from mobile_screen_graph import (
    App,
    Certainty,
    Framework,
    Platform,
    Scope,
    SetupError,
    SourceMap,
    analyze,
    guess_framework,
    guess_platform,
)

from thennow import boards, gitio, lang, paths, resources, surfaces, walk
from thennow.gitio import FileChange
from thennow.graph import CodeGraph, Decl
from thennow.paths import Bucket
from thennow.report import Pick, PrClass, Report
from thennow.surfaces import DIALOG, SCREEN, Surface, Surfaces

CAP = 5                                          # screens proposed for one diff
OPENERS = 6                                      # screens named as the way into a pick
_LATER = ("sign_in", "internal", "safety")       # scopes a signed-out recording cannot show
HOME = Path.home() / ".thennow"


def find_in_repo(repo: Path, base: str, head: str, platform: str = "", framework: str = "",
                 subdir: str = "") -> Report:
    """The screens the change from `base` to `head` may affect, in the repository at
    `repo`. The code is read as it is at `head`, from a copy in thennow's own folder, so
    the checkout is never touched."""
    started = time.monotonic()
    base, head = gitio.resolve(repo, base), gitio.resolve(repo, head)
    changes = gitio.diff(repo, base, head)
    runs = HOME / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=runs, prefix="src-") as folder:
        gitio.write_commit(repo, head, Path(folder))
        report = find(Path(folder), changes, platform, framework, subdir)
    report.base, report.head = base, head
    report.seconds = round(time.monotonic() - started, 1)
    return report


def find(root: Path, changes: list[FileChange], platform: str = "", framework: str = "",
         subdir: str = "") -> Report:
    """The screens `changes` may affect in the app whose source (as changed) is at `root`.
    `subdir`: where the app sits in the source. Platform and framework are read from the
    folder when not given."""
    code_root = root / subdir if subdir else root
    if not code_root.is_dir():
        raise SetupError(f"{subdir!r} is not a folder in the source")
    if not (platform or framework or _has_app(code_root)):
        raise SetupError("no Android or iOS app was found in "
                         + (f"the folder {subdir}" if subdir else "this repository")
                         + ": give --subdir with the app's folder, or --platform and "
                         "--framework if it is built in an unusual way")
    how = Framework.parse(framework or guess_framework(code_root)[0], "thennow")
    where = Platform(platform) if platform else guess_platform(code_root, root)
    exts = lang.code_exts(how, where)
    report = Report("", "", where.value, how.value)

    sorted_files = _sort(changes, exts, subdir, report, code_root)
    inside = _inside(changes, subdir)
    if where is Platform.ANDROID:
        sorted_files = _with_resources(code_root, inside, exts, sorted_files, report)
    laid_out = where is Platform.IOS and any(c.path.endswith(boards.EXTS) for c in inside)
    if not sorted_files and not laid_out:
        report.pr_class = PrClass.NO_SOURCE if report.possible else PrClass.NONE
        report.unjudged = _unjudged(report)
        return report

    source = analyze(App("app", how), where, code_root)
    graph = lang.build(code_root, how, where)
    if laid_out:
        more, notes = boards.uses(code_root, inside, graph)
        sorted_files = _merged(sorted_files, more)
        report.notes += notes
    found = surfaces.find(source, graph, code_root)
    report.notes += found.notes
    report.screens = sorted({s.name for s in found.own if s.kind == SCREEN})
    if not found.own:
        report.notes.append(NO_SCREENS)
    reaches = _walk(sorted_files, graph, found, report)
    _rank(reaches, graph, found, report)
    _openers(report, source, graph, found)
    _tell_apart(report.picks + report.others)
    report.unjudged = _unjudged(report)
    return report


_APP_MARKS = re.compile(r"(?:^build\.gradle(?:\.kts)?|^settings\.gradle(?:\.kts)?|"
                        r"^pubspec\.yaml|^package\.json|^Package\.swift|^project\.yml|"
                        r"^AndroidManifest\.xml|\.xcodeproj|\.xcworkspace)$")
_NOT_THE_APP = {"node_modules", "build", "Pods", "docs", "website"}


def _has_app(folder: Path, depth: int = 3) -> bool:
    """Is there a file that says "this is a mobile app" in `folder` or near its top?"""
    for child in sorted(folder.iterdir()):
        if child.name.startswith(".") or child.name in _NOT_THE_APP:
            continue
        if _APP_MARKS.search(child.name):
            return True
        if depth > 1 and child.is_dir() and not child.is_symlink() and _has_app(child,
                                                                                depth - 1):
            return True
    return False


NO_SCREENS = "no screens were found in this app's code, so nothing can be proposed"
_NOT_READ = ("not read as the app's code on this platform",
             "the change is outside any declaration (types, imports)")
OUTSIDE = "outside the app's folder"
BLIND_IMPORT = "an import changed that cannot be followed by name"


def _unjudged(report: Report) -> list[str]:
    """Why the finder cannot say that the screens it did not name stay the same, in words.
    Empty when every changed file was read and every changed declaration was followed to a
    screen, to the app shell, or to nothing that draws (previews, comments, tests)."""
    out = []
    if NO_SCREENS in report.notes:
        out.append("no screens were found in this app's code")
    unread = report.unread + [s["file"] for s in report.skipped if s["why"] in _NOT_READ]
    if unread:
        out.append("changed code thennow could not read: " + _some(unread))
    outside = [s["file"] for s in report.skipped if s["why"] == OUTSIDE]
    if outside:
        out.append("changed files outside the app's folder, which the app may use: "
                   + _some(outside))
    if report.unreached:
        out.append("changed code no screen was linked to: " + _some(report.unreached))
    return out


_QUIET = ("documentation", "CI or editor settings", "build tooling", "tests or tooling",
          "only comments, imports or test names changed", "only preview code changed")


def worth_reading(report: Report) -> bool:
    """Is there anything in the change a second reading could find? Not when every file is
    documentation, CI, tests or tooling."""
    return bool(report.picks or report.others or report.shell or report.possible
                or report.unreached or report.unjudged
                or any(s["why"] not in _QUIET for s in report.skipped))


def _some(names: list[str], most: int = 4) -> str:
    shown = [Path(n).name for n in names[:most]]
    more = len(names) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


def _inside(changes: list[FileChange], subdir: str) -> list[FileChange]:
    """The changed files that are in the app's folder and still exist, with paths from it."""
    prefix = f"{subdir.strip('/')}/" if subdir else ""
    return [FileChange(c.path[len(prefix):], c.status, c.lines, c.removed, c.added)
            for c in changes if c.status != "D" and c.path.startswith(prefix)]


def _with_resources(code_root: Path, inside: list[FileChange], exts: tuple[str, ...],
                    files: list[FileChange], report: Report) -> list[FileChange]:
    """Add the code lines that use the changed Android resources (layouts, strings,
    drawables...) to the files to walk."""
    found = resources.uses(code_root, inside, exts)
    report.notes += found.notes
    return _merged(files, found.changes)


def _merged(files: list[FileChange], more: list[FileChange]) -> list[FileChange]:
    """`files` with the lines of `more` added: one entry a file."""
    merged = {f.path: f for f in files}
    for use in more:
        if use.path in merged:
            old = merged[use.path]
            merged[use.path] = FileChange(old.path, old.status,
                                          sorted({*old.lines, *use.lines}), old.removed,
                                          old.added)
        else:
            merged[use.path] = use
    return list(merged.values())


def _sort(changes: list[FileChange], exts: tuple[str, ...], subdir: str,
          report: Report, code_root: Path) -> list[FileChange]:
    """The code files to walk, with paths from the app's folder. Everything else is filed
    in the report."""
    code = []
    snapshots: list[str] = []
    prefix = f"{subdir.strip('/')}/" if subdir else ""
    for change in changes:
        if prefix and not change.path.startswith(prefix):
            # another part of the repository. Docs and CI stay what they are; code, a
            # package or a resource there may be one the app uses, which is not known
            kind, why = paths.bucket(change.path, exts)
            if kind is Bucket.SNAPSHOT:
                snapshots.append(change.path)
            else:
                report.skipped.append({"file": change.path,
                                       "why": why if kind is Bucket.IGNORED else OUTSIDE})
            continue
        inside = change.path[len(prefix):]
        kind, why = paths.bucket(inside, exts)
        if kind is Bucket.CODE and change.status == "D":
            report.skipped.append({"file": change.path, "why": "removed file"})
        elif kind is Bucket.CODE:
            walked = _lines(code_root / inside, change)
            if isinstance(walked, str):
                report.skipped.append({"file": change.path, "why": walked})
            else:
                code.append(FileChange(inside, change.status, walked, change.removed,
                                       change.added))
        elif kind in (Bucket.DEPENDENCY, Bucket.RESOURCE):
            report.possible.append({"file": change.path, "why": why})
        elif kind is Bucket.SNAPSHOT:
            snapshots.append(change.path)
        elif kind is Bucket.UNREAD:
            report.unread.append(change.path)
            report.skipped.append({"file": change.path, "why": why})
        else:
            report.skipped.append({"file": change.path, "why": why})
    if snapshots:
        names = sorted({Path(p).stem.split("_")[0] for p in snapshots})
        report.hints.append(f"{len(snapshots)} screenshot test images changed, for: "
                            + ", ".join(names[:8]) + ("..." if len(names) > 8 else ""))
    return code


def _lines(file: Path, change: FileChange) -> list[int] | str:
    """The lines of a changed code file to walk from, or why there are none, in words.

    An import that came or went changes what its name means in the whole file, so every
    line that uses the name is walked from as if it had changed. An unused import leads
    nowhere. One that brings in no name to follow (a whole file in Dart, a module in
    Swift, a wildcard) is said, so the change is still read by Claude."""
    names, blind = paths.imports(change.removed, change.added)
    quiet = paths.invisible(change.removed, change.added)
    uses: list[int] = []
    if names:
        word = re.compile(r"\b(?:" + "|".join(re.escape(n) for n in sorted(names)) + r")\b")
        try:
            text = file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        uses = [n for n, line in enumerate(text.split("\n"), 1)
                if paths.draws(line) and word.search(line)]
    if not quiet:
        return sorted({*change.lines, *uses})
    if uses:
        return uses
    return BLIND_IMPORT if blind else "only comments, imports or test names changed"


def _walk(files: list[FileChange], graph: CodeGraph, found: Surfaces,
          report: Report) -> list[walk.Reach]:
    reaches = []
    for change in files:
        if change.path not in graph.decls:
            report.skipped.append({"file": change.path,
                                   "why": "not read as the app's code on this platform"})
            continue
        by_decl: dict[Decl, list[int]] = {}
        for line in change.lines:
            decl = graph.decl_at(change.path, line)
            if decl is not None:
                by_decl.setdefault(decl, []).append(line)
        live = {d: lines for d, lines in by_decl.items() if not d.preview}
        if not live:
            why = "only preview code changed" if by_decl else \
                "the change is outside any declaration (types, imports)"
            report.skipped.append({"file": change.path, "why": why})
        for decl, lines in live.items():
            reaches.append(walk.reach(graph, found, decl, lines))
    return reaches


def _rank(reaches: list[walk.Reach], graph: CodeGraph, found: Surfaces,
          report: Report) -> None:
    best: dict[Surface, walk.Chain] = {}
    direct: set[Surface] = set()
    changed: dict[Surface, list[str]] = {}
    for reach in reaches:
        for surface, chain in reach.hits.items():
            if surface not in best or len(chain) < len(best[surface]):
                best[surface] = chain
            if reach.start.file in found.own.get(surface, ()):
                direct.add(surface)
            if reach.start.name not in changed.setdefault(surface, []):
                changed[surface].append(reach.start.name)
        if reach.shell is not None and not reach.hits:
            chain_names = [d.name for d in reach.shell]
            if chain_names not in report.shell:
                report.shell.append(chain_names)
        if not reach.hits and reach.shell is None and reach.start.name not in report.unreached:
            report.unreached.append(reach.start.name)

    def order(surface: Surface) -> tuple[bool, bool, int, bool, int, str]:
        return (surface not in direct, surface.scope in _LATER, len(best[surface]),
                surface.kind == DIALOG, -len(changed[surface]), surface.name)

    anchors = {s: d for d, here in found.whole.items() for s in here}
    picks = []
    for surface in sorted(best, key=order):
        chain = best[surface]
        names = [d.name for d in chain]
        if names[-1] != surface.name:
            names.append(surface.name)
        picks.append(Pick(surface.name, surface.kind,
                          "direct" if surface in direct else "shared", len(chain) - 1,
                          surface.scope, surface.file, surface.line, names, changed[surface]))
    report.picks, report.others = picks[:CAP], picks[CAP:]
    for pick, surface in zip(report.picks, sorted(best, key=order), strict=False):
        if surface.kind == DIALOG and surface in anchors:
            shown = walk.reach(graph, found, anchors[surface], past_dialogs=True).hits
            pick.shown_from = [s.name for s in sorted(shown, key=lambda s: (len(shown[s]),
                                                                             s.name))[:3]]
    if direct:
        report.pr_class = PrClass.DIRECT
    elif best:
        report.pr_class = PrClass.SHARED
    elif report.shell:
        report.pr_class = PrClass.SHELL
    elif report.possible:
        report.pr_class = PrClass.NO_SOURCE
    else:
        report.pr_class = PrClass.NONE


def _tell_apart(picks: list[Pick]) -> None:
    """Two screens with one name (`feature/a/Saved.kt`, `feature/b/Saved.kt`) are told
    apart by their folders. A run keeps a screen's recording, path and result under its
    name, so two that share one would share those too."""
    by_name: dict[str, list[Pick]] = {}
    for pick in picks:
        by_name.setdefault(pick.name, []).append(pick)
    for name, same in by_name.items():
        if len(same) < 2:
            continue
        folders = [Path(p.file).parent.parts for p in same]
        for pick, folder in zip(same, folders, strict=True):
            own = [part for part in folder if not all(part in other for other in folders)]
            pick.name = f"{name} ({'/'.join(own) or pick.file})"


def _openers(report: Report, source: SourceMap, graph: CodeGraph, found: Surfaces) -> None:
    """For each picked screen, the screens that open it: the way in, for the explorer.

    Two readings, so no toolkit depends on one. mobile-screen-graph's paths come from
    navigation calls, route names included (React Native's `navigate('Name')`, Compose's
    string routes, Android intents). The code walk finds a screen whose type another
    screen's code names on the way to opening it (Flutter's `Navigator.push(XScreen…)`,
    `pushViewController(X())`), even behind an app's own route helper. Navigation handed
    up as callbacks to the app's root shows in neither: those picks get no openers."""
    by_route: dict[str, list[tuple[int, str]]] = {}
    home = {screen.name: screen.file for screen in source.screens}
    reach: dict[str, tuple[set[str], set[str]]] = {}      # site file: (sources, targets)
    for path in source.paths:
        for site in path.sites:
            ends = reach.setdefault(site.rsplit(":", 1)[0], (set(), set()))
            ends[0].add(path.src)
            ends[1].add(path.dst)

    def own(site: str, src: str) -> bool:
        """A site in the source screen's own file, or in code that few screens share. A
        hook every screen runs, or a deep-link table, links many screens: not a way in."""
        file = site.rsplit(":", 1)[0]
        sources, targets = reach[file]
        return file == home.get(src) or max(len(sources), len(targets)) < surfaces.ROUTER

    for path in source.paths:
        if (path.scope in (Scope.IN, Scope.UNSEEN) and path.src != path.dst
                and any(own(site, path.src) for site in path.sites)):
            # a navigation call is as near as it gets; a bare mention counts as far
            far = 1 if path.certainty is Certainty.CALL else walk.MAX_HOPS
            by_route.setdefault(path.dst, []).append((far, path.src))
    anchors = {s.name: (d, s) for d, here in found.whole.items() for s in here
               if s.kind == SCREEN}

    screens = {d for d, _ in anchors.values()}
    routers: dict[Decl, bool] = {}

    def router(decl: Decl) -> bool:
        """Code that names many screens (a link handler, a route table) can open any of
        them: a chain through it says nothing about where one screen is opened from. A
        hub screen's own code (a home tab that opens many screens) is not one; a screen
        whose own declaration names many (a navigator listing its screens) is."""
        if decl not in routers:
            named = {d for d in graph.named_in(decl, decl.start, decl.end) if d in screens}
            routers[decl] = len(named) >= surfaces.ROUTER
        return routers[decl]

    def direct(name: str) -> list[tuple[int, str]]:
        ranked = list(by_route.get(name, []))
        if name in anchors:
            hits = walk.reach(graph, found, anchors[name][0], past_dialogs=True).hits
            ranked += [(len(c) - 1, s.name) for s, c in hits.items()
                       if s.kind == SCREEN and s.name != name and not router(c[-1])
                       and not any(router(d) and d.file != s.file for d in c[1:-1])]
        return sorted(ranked)

    def passed(opener: str, screen: Surface | Pick) -> bool:
        """A wrapper in the screen's own file (a loading shell that builds it) or a private
        part of another screen is not where to go: what opens it is."""
        if opener not in anchors:
            return False
        decl, surface = anchors[opener]
        return decl.private or surface.file == screen.file

    for pick in report.picks:
        if pick.kind != SCREEN:
            continue
        ranked: list[tuple[int, str]] = []
        for far, name in direct(pick.name):
            if passed(name, pick):
                ranked += [(far + more, n) for more, n in direct(name)]
            else:
                ranked.append((far, name))
        names: list[str] = []
        for _, name in sorted(ranked):
            if name != pick.name and name not in names and not passed(name, pick):
                names.append(name)
        pick.openers = names[:OPENERS]

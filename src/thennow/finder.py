"""The screen finder: from a diff to the screens worth recording.

It sorts the changed files, walks from each changed declaration to the surfaces that run
it, and ranks what it found. It proposes; it does not judge. Whether a screen really looks
different is for the recording to show.
"""

import tempfile
import time
from pathlib import Path

from mobile_screen_graph import (
    App,
    Framework,
    Platform,
    SetupError,
    analyze,
    guess_framework,
    guess_platform,
)

from thennow import gitio, lang, paths, resources, surfaces, walk
from thennow.gitio import FileChange
from thennow.graph import CodeGraph, Decl
from thennow.paths import Bucket
from thennow.report import Pick, PrClass, Report
from thennow.surfaces import DIALOG, Surface, Surfaces

CAP = 5                                          # screens proposed for one diff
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
    how = Framework.parse(framework or guess_framework(code_root)[0], "thennow")
    where = Platform(platform) if platform else guess_platform(code_root, root)
    exts = lang.code_exts(how, where)
    report = Report("", "", where.value, how.value)

    sorted_files = _sort(changes, exts, subdir, report)
    if where is Platform.ANDROID:
        sorted_files = _with_resources(code_root, changes, subdir, exts, sorted_files, report)
    if not sorted_files:
        report.pr_class = PrClass.NO_SOURCE if report.possible else PrClass.NONE
        return report

    source = analyze(App("app", how), where, code_root)
    graph = lang.build(code_root, how, where)
    found = surfaces.find(source, graph, code_root)
    report.notes += found.notes
    if not found.own:
        report.notes.append("no screens were found in this app's code, so nothing can be "
                            "proposed")
    reaches = _walk(sorted_files, graph, found, report)
    _rank(reaches, graph, found, report)
    return report


def _with_resources(code_root: Path, changes: list[FileChange], subdir: str,
                    exts: tuple[str, ...], files: list[FileChange],
                    report: Report) -> list[FileChange]:
    """Add the code lines that use the changed Android resources (layouts, strings,
    drawables...) to the files to walk."""
    prefix = f"{subdir.strip('/')}/" if subdir else ""
    inside = [FileChange(c.path[len(prefix):], c.status, c.lines, c.removed, c.added)
              for c in changes if c.status != "D" and c.path.startswith(prefix)]
    found = resources.uses(code_root, inside, exts)
    report.notes += found.notes
    merged = {f.path: f for f in files}
    for use in found.changes:
        if use.path in merged:
            old = merged[use.path]
            merged[use.path] = FileChange(old.path, old.status,
                                          sorted({*old.lines, *use.lines}), old.removed,
                                          old.added)
        else:
            merged[use.path] = use
    return list(merged.values())


def _sort(changes: list[FileChange], exts: tuple[str, ...], subdir: str,
          report: Report) -> list[FileChange]:
    """The code files to walk, with paths from the app's folder. Everything else is filed
    in the report."""
    code = []
    snapshots: list[str] = []
    prefix = f"{subdir.strip('/')}/" if subdir else ""
    for change in changes:
        if prefix and not change.path.startswith(prefix):
            report.skipped.append({"file": change.path, "why": "outside the app's folder"})
            continue
        inside = change.path[len(prefix):]
        kind, why = paths.bucket(inside, exts)
        if kind is Bucket.CODE and change.status == "D":
            report.skipped.append({"file": change.path, "why": "removed file"})
        elif kind is Bucket.CODE and paths.invisible(change.removed, change.added):
            report.skipped.append({"file": change.path,
                                   "why": "only comments, imports or test names changed"})
        elif kind is Bucket.CODE:
            code.append(FileChange(inside, change.status, change.lines, change.removed,
                                   change.added))
        elif kind in (Bucket.DEPENDENCY, Bucket.RESOURCE):
            report.possible.append({"file": change.path, "why": why})
        elif kind is Bucket.SNAPSHOT:
            snapshots.append(change.path)
        else:
            report.skipped.append({"file": change.path, "why": why})
    if snapshots:
        names = sorted({Path(p).stem.split("_")[0] for p in snapshots})
        report.hints.append(f"{len(snapshots)} screenshot test images changed, for: "
                            + ", ".join(names[:8]) + ("..." if len(names) > 8 else ""))
    return code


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

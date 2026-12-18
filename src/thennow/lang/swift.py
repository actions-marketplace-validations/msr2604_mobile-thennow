"""Swift: top-level declarations, types nested one level down, and who names whom.

Swift has no per-name imports, so a name means every declaration of that name the file can
see: its own, and any that is not private. Two things keep that from spreading too far.
A nested type (`extension Editor { struct MainView }`) is matched only as `Editor.MainView`
or from inside `Editor`. And an extension of a type the app does not declare (`extension
View { func withRouter() }`) is read member by member, each matched only as `.withRouter`.
"""

import re
from dataclasses import replace
from pathlib import Path

from mobile_screen_graph import scan

from thennow.graph import CodeGraph, Decl
from thennow.lang import layout, objc
from thennow.lang.layout import Head, Text

EXTS = (".swift",)
_MODS = (r"(?:(?:public|private|fileprivate|internal|open|final|static|nonisolated|indirect|"
         r"override|mutating|lazy|package|dynamic|required|convenience|weak|unowned)"
         r"(?:\(set\))?\s+)*")
_HEAD = re.compile(rf"^\s*((?:@\w+(?:\([^()]*\))?\s+)*)({_MODS})"
                   r"(struct|class|enum|protocol|actor|extension|func|var|let|typealias)\b\s+"
                   r"([\w.]+)(.*)")
_PREVIEW_MACRO = re.compile(r"^\s*#Preview\b")
_TYPES = frozenset({"struct", "class", "enum", "actor", "protocol"})
_MEMBERS = frozenset({"func", "var", "let"})
_DRAWS = re.compile(r"\b(?:View|ViewModifier|UIViewRepresentable|UIViewControllerRepresentable|"
                    r"ToolbarContent|Scene|App|UIViewController|UIView)\b")
_ROOT = re.compile(r":[^{]*\bApp\b")
_WINDOW = re.compile(r"\bWindowGroup\b")


def parse(line: str, index: int) -> Head | None:
    if _PREVIEW_MACRO.match(line):
        return Head(index, "preview", "#Preview", "", "")
    m = _HEAD.match(line)
    if m is None or m.group(4) in _MEMBERS:        # `class func`, `class var`
        return None
    return Head(index, m.group(3), m.group(4), m.group(1) + m.group(2), m.group(5))


def read(root: Path, graph: CodeGraph) -> None:
    """Add the Swift under `root` to `graph`, and the Objective-C next to it (objc.py): the
    declarations, then the uses."""
    texts = [layout.read(p, root) for p in scan.source_files(root, EXTS)]
    tops = {t.rel: layout.until_next(t, layout.heads(t, 0, 0, len(t.lines) - 1, parse),
                                     len(t.lines) - 1) for t in texts}
    nested = {t.rel: [(head, start, end, _inside(t, head, end, _TYPES))
                      for head, start, end in tops[t.rel]] for t in texts}
    declared = {head.name.rpartition(".")[2] for found in tops.values()
                for head, _, _ in found if head.keyword in _TYPES}
    declared |= {inner.name for found in nested.values()
                 for _, _, _, inners in found for inner, _, _ in inners}
    # the app's own types that draw: an extension of one is code that draws too
    draws = {head.name.rpartition(".")[2] for found in tops.values() for head, _, _ in found
             if head.keyword in _TYPES and _DRAWS.search(head.rest.partition("{")[0])}
    members: set[Decl] = set()
    parts: set[Decl] = set()                 # extensions of the app's own types
    for t in texts:
        for head, start, end, inners in nested[t.rel]:
            owner, _, name = head.name.rpartition(".")
            if head.keyword == "extension" and name not in declared:
                for inner, first, last in _inside(t, head, end, _MEMBERS):
                    members.add(_decl(t, inner, first, last, name))
                continue
            decl = _decl(t, Head(head.index, head.keyword, name, head.mods, head.rest),
                         start, end, owner)
            if head.keyword == "extension":
                decl = replace(decl, ui=decl.ui or name in draws, type=True)
                parts.add(decl)
            graph.add(decl)
            for inner, first, last in inners:
                graph.add(_decl(t, inner, first, last, name))
    for member in members:
        graph.add(member)
    objc_texts, objc_parts = objc.declare(root, graph)
    parts |= objc_parts
    graph.seal()
    by_name: dict[str, list[Decl]] = {}
    for found_decls in graph.decls.values():
        for d in found_decls:
            if d not in parts:
                by_name.setdefault(d.name, []).append(d)
    for part in parts:
        for whole in by_name.get(part.name, ()):
            if whole.type and whole.owner == part.owner:
                graph.link(whole, whole.line, part)
    for t in texts:
        _link(t, graph, by_name, members)
    objc.link(objc_texts, graph, by_name)


def _inside(text: Text, outer: Head, end: int,
            keywords: frozenset[str]) -> list[tuple[Head, int, int]]:
    """The declarations of `keywords` one level inside `outer`, each with its lines."""
    if outer.keyword not in _TYPES and outer.keyword != "extension":
        return []
    found = [h for h in layout.heads(text, 1, outer.index + 1, end, parse)
             if h.keyword in keywords]
    return [(h, layout.lead(text, h.index), layout.block_end(text, h.index, 1)) for h in found]


def _decl(text: Text, head: Head, start: int, end: int, owner: str) -> Decl:
    body = "\n".join(text.lines[head.index:end + 1])
    inherits = head.rest.partition("{")[0]
    return Decl(
        text.rel, head.name, head.index + 1, start + 1, end + 1, owner=owner,
        private=re.search(r"\b(?:private|fileprivate)\b", head.mods) is not None,
        preview=head.keyword == "preview" or "PreviewProvider" in inherits,
        ui=_DRAWS.search(inherits) is not None,
        type=head.keyword in _TYPES,
        host=_ROOT.search(":" + inherits.partition(":")[2]) is not None
        or (head.keyword in _TYPES and _WINDOW.search(body) is not None))


def _link(text: Text, graph: CodeGraph, by_name: dict[str, list[Decl]],
          members: set[Decl]) -> None:
    for i, line in enumerate(text.lines, 1):
        for m in layout.WORD.finditer(line):
            found = by_name.get(m.group())
            if not found:
                continue
            user = graph.decl_at(text.rel, i)
            if user is None or (user.line == i and user.name == m.group()):
                continue
            before = line[:m.start()].rstrip()
            dotted = before.endswith(".")
            said = layout.WORD.findall(before[-80:])[-1:] if dotted else []
            for used in found:
                if used.private and used.file != text.rel:
                    continue
                if used in members:
                    if not dotted or line.lstrip().startswith("case "):
                        continue                 # `case .suggestions:` is an enum case
                elif used.owner:
                    inside = used.owner in (user.name, user.owner)
                    if not (inside or said == [used.owner]):
                        continue
                elif dotted and used.name[:1].islower():
                    continue                     # `.padding`, not the global `padding`
                graph.link(user, i, used)

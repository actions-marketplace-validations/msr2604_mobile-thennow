"""Dart: top-level classes, mixins, enums, extensions, functions and values, and who names
whom.

A Dart file is a list of top-level items, each ending at a `;` or at the `}` that closes its
body, so the items are found by reading the text once with every bracket counted (strings
and comments blanked first). Members of a class are not declarations here: the class is
the unit, as in the Kotlin reader.

A name means a declaration the way Dart scopes it, as far as text allows: one in the same
library (a file and its `part` files) first, else a public one in a file the library
imports, or that such a file exports. `package:` imports are resolved to the packages
inside the app's folder (each `pubspec.yaml`); a package from outside cannot be walked.
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from mobile_screen_graph import scan
from mobile_screen_graph.code import read_code
from mobile_screen_graph.lang.dart import mask_strings

from thennow.graph import CodeGraph, Decl
from thennow.lang.layout import WORD

EXTS = (".dart",)
_OPEN, _CLOSE = "{([", "})]"
_ANNOTATION = re.compile(r"\s*@[\w.]+(?:\s*\((?:[^()]|\([^()]*\))*\))?")
_TYPE = re.compile(r"(?:(?:abstract|base|final|sealed|interface|mixin)\s+)*"
                   r"(class|mixin|enum)\s+(?:const\s+)?(\w+)")   # `class const Foo(...)`
_EXT_TYPE = re.compile(r"extension\s+type\s+(?:const\s+)?(\w+)")
_EXTENSION = re.compile(r"extension\s+(?:(\w+)\s*)?(?:<[^>]*>\s*)?on\s+([\w.]+)")
_TYPEDEF = re.compile(r"typedef\s+(?:(\w+)\s*(?:<[^>]*>)?\s*=|.*?(\w+)\s*(?:<[^>]*>)?\s*\()")
_NOT_DECL = re.compile(r"(?:import|export|part|library)\b")
_GENERIC_TAIL = re.compile(r"<[^<>]*(?:<[^<>]*>[^<>]*)*>\s*$")
_SUPER = re.compile(r"\bextends\s+(?:[\w$]+\.)?([\w$]+)")
# `class _FooState extends State<Foo>`: the state belongs to its widget, it does not use it
_STATE_OF = re.compile(r"\bextends\s+(?:[\w$]+\.)?\w*State\s*<\s*(?:[\w$]+\.)?([\w$]+)")
_UI_SUPER = re.compile(r"(?:Widget|State|Screen|Page|View)$")
_HOST = re.compile(r"\b(?:MaterialApp|CupertinoApp|WidgetsApp)(?:\s*\.\s*router)?\s*\(|"
                   r"\brunApp\s*\(")
_URI = re.compile(r"""^\s*(import|export|part)\s+(?!of\b)((?:'[^'\n]*'|"[^"\n]*"|"""
                  r"""\s+if\s*\([^)\n]*\)\s*|\s)+)""", re.M)
_QUOTED = re.compile(r"""'([^'\n]*)'|"([^"\n]*)\"""")
_PUBSPEC_NAME = re.compile(r"^name:\s*['\"]?([\w-]+)", re.M)


@dataclass(frozen=True, slots=True)
class _Item:
    name: str
    kind: str                  # class, mixin, enum, extension, typedef, function, value
    head: str                  # the item's text up to its body, annotations left out
    start: int                 # lines, from 0
    line: int
    end: int
    preview: bool


@dataclass(slots=True)
class _File:
    rel: str
    lines: list[str]                                         # strings and comments blanked
    items: list[_Item] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)         # files, from the root
    exports: list[str] = field(default_factory=list)
    parts: list[str] = field(default_factory=list)


def read(root: Path, graph: CodeGraph) -> None:
    """Add the Dart under `root` to `graph`: its declarations, then the uses."""
    packages = _packages(root)
    files: dict[str, _File] = {}
    for path in scan.source_files(root, EXTS):
        rel = path.relative_to(root).as_posix()
        code = read_code(path)
        masked = mask_strings(code)
        f = _File(rel, masked.split("\n"), _items(masked))
        _uris(code, rel, packages, f)
        files[rel] = f
    for f in files.values():
        f.imports = [p for p in f.imports if p in files]
        f.exports = [p for p in f.exports if p in files]
        f.parts = [p for p in f.parts if p in files]
    owner = {part: f.rel for f in files.values() for part in f.parts}
    ui_types = _ui_types(files)
    decls: dict[str, list[Decl]] = {}
    for f in files.values():
        for item in f.items:
            body = "\n".join(f.lines[item.line:item.end + 1])
            decl = Decl(
                f.rel, item.name, item.line + 1, item.start + 1, item.end + 1,
                private=item.name.startswith("_") or item.kind == "extension",
                preview=item.preview,
                ui=item.name in ui_types if item.kind == "class"
                else item.kind == "function" and "Widget" in item.head.split("(")[0],
                host=_HOST.search(body) is not None, type=item.kind == "class")
            graph.add(decl)
            decls.setdefault(item.name, []).append(decl)
    graph.seal()
    library = {rel: owner.get(rel, rel) for rel in files}
    members: dict[str, set[str]] = {}
    for rel, lib in library.items():
        members.setdefault(lib, set()).add(rel)
    for f in files.values():
        owned = {(item.line + 1, m.group(1)) for item in f.items
                 if item.kind == "class" and (m := _STATE_OF.search(item.head)) is not None}
        _link(f, graph, decls, _seen(f.rel, files, library, members), members[library[f.rel]],
              owned)


def _items(masked: str) -> list[_Item]:
    """The top-level items of a file: each starts where the one before it ended."""
    out: list[_Item] = []
    depth, start, line, looking = 0, -1, 0, True
    starts: list[tuple[int, int]] = []            # (offset, line) of each item's first char
    ends: list[int] = []
    for i, ch in enumerate(masked):
        if ch == "\n":
            line += 1
            continue
        if looking and depth == 0 and not ch.isspace() and ch != ";":
            start, looking = i, False
            starts.append((i, line))
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            depth = max(0, depth - 1)
            if depth == 0 and ch == "}" and start >= 0 and _body_closed(masked, start, i):
                ends.append(line)
                looking = True
        elif ch == ";" and depth == 0 and start >= 0 and not looking:
            ends.append(line)
            looking = True
    for n, (offset, first) in enumerate(starts):
        last = ends[n] if n < len(ends) else line
        text = masked[offset:offset + 2000]
        if (item := _item(text, first, last)) is not None:
            out.append(item)
    return out


def _body_closed(masked: str, start: int, close: int) -> bool:
    """Does the `}` at `close` end the item that starts at `start`? It does unless the item
    is a value whose initializer goes on after it (`final m = {...};` ends at the `;`)."""
    head = masked[start:close]
    cut = re.search(r"[({]|=>|(?<![=!<>])=(?![=>])", head)
    return cut is None or cut.group() != "="


def _item(text: str, first: int, last: int) -> _Item | None:
    lead = 0
    preview = False
    while (m := _ANNOTATION.match(text, lead)) is not None and m.end() > lead:
        preview = preview or re.match(r"\s*@(?:\w+\.)?Preview\b", m.group()) is not None
        lead = m.end()
    rest = text[lead:].lstrip()
    line = first + text[:len(text) - len(rest)].count("\n")
    flat = " ".join(rest[:600].split())
    for mod in ("external ", "augment "):
        flat = flat.removeprefix(mod)
    if _NOT_DECL.match(flat):
        return None
    if (m := _TYPE.match(flat)) is not None:
        return _Item(m.group(2), m.group(1), _head(flat), first, line, last, preview)
    if (m := _EXT_TYPE.match(flat)) is not None:
        return _Item(m.group(1), "class", _head(flat), first, line, last, preview)
    if (m := _EXTENSION.match(flat)) is not None:
        name = m.group(1) or f"on {m.group(2)}"
        return _Item(name, "extension", _head(flat), first, line, last, preview)
    if flat.startswith("typedef"):
        m = _TYPEDEF.match(flat)
        if m is None:
            return None
        return _Item(m.group(1) or m.group(2), "typedef", flat, first, line, last, preview)
    cut = re.search(r"[({;]|=>|(?<![=!<>])=(?![=>])", flat)
    if cut is None:
        return None
    before = _GENERIC_TAIL.sub("", flat[:cut.start()].rstrip())
    words = WORD.findall(before)
    if not words:
        return None
    kind = "function" if cut.group() in ("(", "{", "=>") else "value"
    return _Item(words[-1], kind, flat[:cut.end()], first, line, last, preview)


def _packages(root: Path) -> dict[str, str]:
    """The packages inside `root`: name -> its folder, from the root."""
    out: dict[str, str] = {}
    for pubspec in sorted(root.glob("**/pubspec.yaml")):
        rel = pubspec.parent.relative_to(root)
        if any(part.startswith(".") or part in {"build", "ios", "android"}
               for part in rel.parts):
            continue
        m = _PUBSPEC_NAME.search(pubspec.read_text(encoding="utf-8", errors="ignore"))
        if m is not None:
            out.setdefault(m.group(1), rel.as_posix())
    return out


def _uris(code: str, rel: str, packages: dict[str, str], f: _File) -> None:
    here = os.path.dirname(rel)
    for m in _URI.finditer(code):
        found = []
        for q in _QUOTED.finditer(m.group(2)):
            uri = q.group(1) if q.group(1) is not None else q.group(2)
            if uri.startswith("dart:"):
                continue
            if uri.startswith("package:"):
                name, _, path = uri[len("package:"):].partition("/")
                if name not in packages:
                    continue
                target = os.path.join(packages[name], "lib", path)
            else:
                target = os.path.join(here, uri)
            found.append(os.path.normpath(target).replace(os.sep, "/").removeprefix("./"))
        {"import": f.imports, "export": f.exports, "part": f.parts}[m.group(1)].extend(found)


def _head(flat: str) -> str:
    """A declaration up to its body's `{`, past braces inside parentheses or brackets
    (`class const Foo({super.key}) extends ...`)."""
    depth = 0
    for i, ch in enumerate(flat):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(depth - 1, 0)
        elif ch == "{" and depth == 0:
            return flat[:i]
    return flat


def _ui_types(files: dict[str, _File]) -> set[str]:
    """Classes that are widgets or widget states: their superclass says so, or is one."""
    supers = {}
    for f in files.values():
        for item in f.items:
            if item.kind == "class":
                m = _SUPER.search(item.head)
                supers[item.name] = m.group(1) if m else ""
    ui = {name for name, sup in supers.items() if sup and _UI_SUPER.search(sup)}
    grown = True
    while grown:
        more = {name for name, sup in supers.items() if sup in ui} - ui
        ui |= more
        grown = bool(more)
    return ui


def _seen(rel: str, files: dict[str, _File], library: dict[str, str],
          members: dict[str, set[str]]) -> set[str]:
    """The files whose public declarations code in `rel` can name: every file of each
    library that `rel`'s library imports, with what those export, all the way down."""
    out: set[str] = set()
    todo = [imp for member in members[library[rel]] for imp in files[member].imports]
    while todo:
        target = todo.pop()
        lib = library.get(target, target)
        if lib in out:
            continue
        out.add(lib)
        for member in members.get(lib, {lib}):
            out.add(member)
            todo.extend(files[member].exports)
    return out


def _link(f: _File, graph: CodeGraph, decls: dict[str, list[Decl]], seen: set[str],
          own: set[str], owned: set[tuple[int, str]]) -> None:
    """Link each name in `f` to what it means. `owned`: a state class's widget, named in
    the state's head (by line, from 1), which is not a use."""
    for i, line in enumerate(f.lines, 1):
        for m in WORD.finditer(line):
            word = m.group()
            found = decls.get(word)
            if not found:
                continue
            user = graph.decl_at(f.rel, i)
            if user is None or (user.line == i and user.name == word) or (i, word) in owned:
                continue
            meant = [d for d in found if d.file in own] or [
                d for d in found if not d.private and d.file in seen]
            for used in meant:
                graph.link(user, i, used)

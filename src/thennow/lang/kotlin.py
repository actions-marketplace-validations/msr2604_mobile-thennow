"""Kotlin, and the Java next to it: top-level functions, types and values, and who names
whom. The two languages share packages and imports, so one reader takes both (java.py says
what a Java line declares).

A name is matched to a declaration the way Kotlin itself would, as far as text allows: a
declaration in the same file first, else one whose package the file is in or imports (by
name, with `*`, or under an alias). A private declaration is seen only in its own file.
Members of a class are not declarations here: the class is the unit.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from mobile_screen_graph import scan

from thennow.graph import CodeGraph, Decl
from thennow.lang import java, layout
from thennow.lang.layout import Head, Text

EXTS = (".kt",)
_MODS = (r"(?:(?:public|private|internal|protected|actual|expect|inline|suspend|override|open|"
         r"abstract|final|sealed|data|enum|annotation|value|inner|const|lateinit|tailrec|"
         r"operator|infix|external)\s+)*")
_HEAD = re.compile(rf"^\s*((?:@[\w.:]+(?:\([^()]*\))?\s+)*)({_MODS})"
                   r"(fun\s+interface|fun|class|object|interface|val|var|typealias)\b\s*(.*)")
_RECEIVER = r"(?:<[^>]+>\s*)?(?:[\w?]+(?:<[^<>]*(?:<[^<>]*>[^<>]*)*>)?\??\.)*"
_FUN_NAME = re.compile(rf"{_RECEIVER}(\w+)\s*\(")
_VALUE_NAME = re.compile(rf"{_RECEIVER}(\w+)")
_TYPE_NAME = re.compile(r"(\w+)")
_PACKAGE = re.compile(r"^\s*package\s+([\w.]+)")
_IMPORT = re.compile(r"^\s*import\s+([\w.]+?)(\.\*)?(?:\s+as\s+(\w+))?\s*;?\s*$")
# the calls that hold an app's navigation or its root content
_HOST = re.compile(r"\b(?:NavHost|NavDisplay|AnimatedNavHost)\s*\(|\bsetContent\s*[({]")
_PREVIEW = re.compile(r"@Preview\b")


def parse(line: str, index: int) -> Head | None:
    m = _HEAD.match(line)
    if m is None:
        return None
    keyword, rest = " ".join(m.group(3).split()), m.group(4)
    if keyword == "fun":
        name = _FUN_NAME.match(rest)
    elif keyword in ("val", "var"):
        name = _VALUE_NAME.match(rest)
    else:
        name = _TYPE_NAME.match(rest)
    if name is None:
        return None
    return Head(index, keyword, name.group(1), m.group(1) + m.group(2), rest[name.end():])


@dataclass(slots=True)
class _File:
    text: Text
    package: str = ""
    imports: set[str] = field(default_factory=set)          # full names
    stars: set[str] = field(default_factory=set)            # packages imported whole
    aliases: dict[str, str] = field(default_factory=dict)   # local name -> full name


def _header(text: Text) -> _File:
    f = _File(text)
    for i, line in enumerate(text.lines):
        if text.depth[i] != (0, 0):
            continue
        if (m := _PACKAGE.match(line)) is not None:
            f.package = m.group(1)
        elif (m := _IMPORT.match(line)) is not None:
            if m.group(2):
                f.stars.add(m.group(1))
            elif m.group(3):
                f.aliases[m.group(3)] = m.group(1)
            else:
                f.imports.add(m.group(1))
    return f


def read(root: Path, graph: CodeGraph) -> None:
    """Add the Kotlin and Java under `root` to `graph`: the declarations, then the uses."""
    files = [_header(layout.read(p, root))
             for p in scan.source_files(root, EXTS + java.EXTS)]
    spans = {f.text.rel: layout.until_next(f.text, layout.heads(
        f.text, 0, 0, len(f.text.lines) - 1,
        java.parse if f.text.rel.endswith(java.EXTS) else parse), len(f.text.lines) - 1)
        for f in files}
    previews = {"Preview"} | {
        head.name for f in files for head, start, _ in spans[f.text.rel]
        if "annotation" in head.mods and _marked(f.text, start, head, {"Preview"})}
    package: dict[str, str] = {}
    for f in files:
        package[f.text.rel] = f.package
        for head, start, end in spans[f.text.rel]:
            above = "\n".join(f.text.lines[start:head.index + 1])
            body = "\n".join(f.text.lines[head.index:end + 1])
            graph.add(Decl(
                f.text.rel, head.name, head.index + 1, start + 1, end + 1,
                private=re.search(r"\bprivate\b", head.mods) is not None,
                preview=_marked(f.text, start, head, previews) and "annotation" not in head.mods,
                ui="@Composable" in above, host=_HOST.search(body) is not None))
    graph.seal()
    by_name: dict[str, list[Decl]] = {}
    for found in graph.decls.values():
        for d in found:
            by_name.setdefault(d.name, []).append(d)
    for f in files:
        _link(f, graph, by_name, package)


def _marked(text: Text, start: int, head: Head, names: set[str]) -> bool:
    """Is the declaration annotated with one of `names`?"""
    above = "\n".join(text.lines[start:head.index + 1])
    return any(n in names for n in re.findall(r"@(?:[\w.]+\.)?(\w+)", above))


def _link(f: _File, graph: CodeGraph, by_name: dict[str, list[Decl]],
          package: dict[str, str]) -> None:
    rel = f.text.rel
    for i, line in enumerate(f.text.lines, 1):
        for m in layout.WORD.finditer(line):
            word = m.group()
            full = f.aliases.get(word, "")
            found = by_name.get(full.rpartition(".")[2] if full else word)
            if not found:
                continue
            user = graph.decl_at(rel, i)
            if user is None or (user.line == i and user.name == word):
                continue
            for used in _meant(found, f, full, package):
                graph.link(user, i, used)


def _meant(found: list[Decl], f: _File, full: str, package: dict[str, str]) -> list[Decl]:
    """The declarations among `found` (all of one name) that a use in file `f` means."""
    if full:                                   # imported under another name
        return [d for d in found if f"{package[d.file]}.{d.name}" == full]
    same = [d for d in found if d.file == f.text.rel]
    if same:
        return same
    return [d for d in found if not d.private and (
        package[d.file] == f.package or package[d.file] in f.stars
        or f"{package[d.file]}.{d.name}" in f.imports)]

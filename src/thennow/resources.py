"""Android resources: from a changed layout, string, drawable or other resource to the code
lines that use it, so the walk can start from code.

A layout reaches code as `R.layout.name` or its view-binding class (`NameBinding`), or
through another XML file that names it (`@layout/name` in an `<include>`), which is followed
in turn. Other resources work the same way through `R.<type>.<name>` and `@<type>/<name>`.
Translations (`values-fr/strings.xml`) are left out: the recording runs in the default
language.
"""

import re
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from thennow.gitio import FileChange

MAX_SITES = 30                       # code lines walked from one diff's resources
_RES_FILE = re.compile(r"(?:^|/)res/(?P<type>[a-z]+)(?P<qual>-[\w+-]+)?/(?P<name>[^/.]+)\.\w+$")
_LANGUAGE = re.compile(r"^-(?:[a-z]{2,3}(?:-r[A-Z]{2})?|b\+[\w+]+)(?:-|$)")
_VALUE = re.compile(r"<(?P<tag>string|plurals|dimen|color|style|bool|integer|"
                    r"string-array|integer-array|array)\b[^>]*\bname\s*=\s*\"(?P<name>[^\"]+)\"")
_TYPE_OF_TAG = {"string-array": "array", "integer-array": "array"}
_SKIP_DIRS = {"build", ".gradle", ".git", "test", "androidTest", "testDebug"}


@dataclass(frozen=True, slots=True)
class Resource:
    type: str                        # layout, string, drawable, dimen, style, ...
    name: str

    @property
    def says(self) -> str:
        return f"@{self.type}/{self.name}"


@dataclass(slots=True)
class Uses:
    """Where the changed resources are used in code."""

    changes: list[FileChange] = field(default_factory=list)   # code lines to walk from
    notes: list[str] = field(default_factory=list)


def changed(change: FileChange) -> list[Resource]:
    """The resources one changed file defines. A values file defines those whose lines
    changed; any other file defines one, named after the file."""
    match = _RES_FILE.search(change.path)
    if match is None or _LANGUAGE.match(match["qual"] or ""):
        return []
    kind, name = match["type"], match["name"]
    if kind != "values":
        return [Resource(kind, name)]
    found = []
    for line in [*change.removed, *change.added]:
        for value in _VALUE.finditer(line):
            tag = value["tag"]
            res = Resource(_TYPE_OF_TAG.get(tag, tag), value["name"])
            if res not in found:
                found.append(res)
    return found


def uses(root: Path, changes: list[FileChange], exts: tuple[str, ...]) -> Uses:
    """The code lines that use the resources `changes` define, following XML files that
    name them (an `<include>`d layout, a style, a drawable) up to code."""
    start = [r for c in changes for r in changed(c)]
    out = Uses()
    if not start:
        return out
    xml, code = _files(root, exts)
    seen = set(start)
    queue = deque(start)
    sites: dict[str, set[int]] = {}
    via: dict[str, list[str]] = {}
    while queue:
        res = queue.popleft()
        for path, text in xml.items():
            for parent in _named_in(text, path, res):
                if parent not in seen:
                    seen.add(parent)
                    queue.append(parent)
        pattern = _in_code(res)
        for path, text in code.items():
            for number, line in enumerate(text.splitlines(), 1):
                if pattern.search(line):
                    sites.setdefault(path, set()).add(number)
                    via.setdefault(path, []).append(res.says)
    count = sum(len(lines) for lines in sites.values())
    if count > MAX_SITES:
        out.notes.append(f"the changed resources are used in {count} places in code; "
                         f"the first {MAX_SITES} are walked")
    left = MAX_SITES
    for path in sorted(sites):
        lines = sorted(sites[path])[:left]
        left -= len(lines)
        if lines:
            out.changes.append(FileChange(path, "M", lines))
            names = ", ".join(dict.fromkeys(via[path]))
            out.notes.append(f"{names} is used in {path}")
        if left <= 0:
            break
    return out


def _files(root: Path, exts: tuple[str, ...]) -> tuple[dict[str, str], dict[str, str]]:
    xml: dict[str, str] = {}
    code: dict[str, str] = {}
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if any(part in _SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1]):
            continue
        name = str(rel)
        if path.suffix == ".xml" and "/res/" in f"/{name}":
            match = _RES_FILE.search(name)
            if match is None or _LANGUAGE.match(match["qual"] or ""):
                continue
        elif not name.endswith(exts):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        (xml if path.suffix == ".xml" else code)[name] = text
    return xml, code


def _named_in(text: str, path: str, res: Resource) -> list[Resource]:
    """The resources in the XML file at `path` that name `res`: the file itself, or in a
    values file the style that names it."""
    pattern = re.compile(rf"@{res.type}/{re.escape(res.name)}\b")
    if not pattern.search(text):
        return []
    match = _RES_FILE.search(path)
    if match is None:
        return []
    if match["type"] != "values":
        return [Resource(match["type"], match["name"])]
    found = []
    current: Resource | None = None
    for line in text.splitlines():
        value = _VALUE.search(line)
        if value is not None:
            tag = value["tag"]
            current = Resource(_TYPE_OF_TAG.get(tag, tag), value["name"])
        if current is not None and pattern.search(line) and current not in found:
            found.append(current)
    return found


def _in_code(res: Resource) -> re.Pattern[str]:
    name = re.escape(res.name.replace(".", "_"))
    words = [rf"\bR\.{res.type}\.{name}\b"]
    if res.type == "layout":
        binding = "".join(part[:1].upper() + part[1:] for part in res.name.split("_"))
        words.append(rf"\b{binding}Binding\b")
    return re.compile("|".join(words))

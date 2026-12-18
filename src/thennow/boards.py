"""Storyboards and xib files: from a changed one to the classes it lays out.

Interface Builder files are XML. A screen in one names its class with `customClass`, and
so does a custom cell or view inside it. A changed line belongs to the scene it is in (a
storyboard holds many), and to the nearest element above it that names a class. In a xib,
which holds one piece of UI, the class is the File's Owner or the top view's.

This is the iOS side of what resources.py does for Android layouts: it turns a change with
no code in it into code to walk from.
"""

import re
from pathlib import Path

from thennow.gitio import FileChange
from thennow.graph import CodeGraph

EXTS = (".storyboard", ".xib")
_CLASS = re.compile(r"\bcustomClass=\"(\w+)\"")
_SCENE = re.compile(r"<scene\b")


def named(text: str, lines: list[int]) -> list[str]:
    """The classes the changed `lines` (counted from 1) of an Interface Builder file belong
    to. With no line to go by (only removals), every class the file names."""
    rows = text.split("\n")
    every = list(dict.fromkeys(_CLASS.findall(text)))
    if not lines:
        return every
    found: list[str] = []
    for number in lines:
        at = min(max(number, 1), len(rows)) - 1
        top = next((i for i in range(at, -1, -1) if _SCENE.search(rows[i])), 0)
        end = next((i for i in range(at + 1, len(rows)) if _SCENE.search(rows[i])), len(rows))
        scene = _CLASS.findall("\n".join(rows[top:end]))
        above = next((m.group(1) for i in range(at, top - 1, -1)
                      if (m := _CLASS.search(rows[i])) is not None), "")
        # the screen the line is on (the first class of its scene), and the cell or view
        # it is in
        for name in (scene[:1] + ([above] if above else [])):
            if name not in found:
                found.append(name)
    return found


def uses(root: Path, changes: list[FileChange], graph: CodeGraph) -> tuple[list[FileChange],
                                                                          list[str]]:
    """For changed storyboards and xibs (paths from `root`): the declarations of the
    classes they lay out, as changes to walk from, and what was found, in words."""
    out: dict[str, set[int]] = {}
    notes = []
    for change in changes:
        if not change.path.endswith(EXTS) or change.status == "D":
            continue
        try:
            text = (root / change.path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        known = []
        for name in named(text, change.lines):
            for decls in graph.decls.values():
                for decl in decls:
                    if decl.name == name and decl.type:
                        out.setdefault(decl.file, set()).add(decl.line)
                        if name not in known:
                            known.append(name)
        if known:
            notes.append(f"{Path(change.path).name} lays out {', '.join(known)}")
    return [FileChange(file, "M", sorted(lines)) for file, lines in out.items()], notes

"""Objective-C: classes, and who names whom.

A class is written in pieces: `@interface Name : Base` in a header says what it is,
`@implementation Name` holds its code, and categories (`@implementation Name (Sharing)`)
add more, often in files of their own. The `@interface` with a base class is the class;
every other piece is a part of it, tied to it the way a Swift extension is tied to its
type (swift.py): a change in a part leads to the class, not to whoever uses the class.

The Swift reader calls this one, because an iOS app is often part Swift, part Objective-C,
and a name means the same class in both.
"""

import re
from pathlib import Path

from mobile_screen_graph import scan

from thennow.graph import CodeGraph, Decl
from thennow.lang import layout
from thennow.lang.layout import Text

EXTS = (".m", ".mm", ".h")
_PIECE = re.compile(r"^\s*@(interface|implementation)\s+(\w+)\s*(?:<[^>]*>)?\s*"
                    r"(\([^)]*\))?\s*(?::\s*(\w+))?")
_END = re.compile(r"^\s*@end\b")
_DRAWS = re.compile(r"(?:ViewController|View|Cell|Control|Window|Bar|Button|Label|Field)$")


def declare(root: Path, graph: CodeGraph) -> tuple[list[Text], set[Decl]]:
    """Add the Objective-C classes under `root` to `graph`. Gives the files read, and the
    declarations that are parts of a class (to be tied to it once all are known). A part
    of a class that draws is code that draws."""
    texts = [layout.read(p, root) for p in scan.source_files(root, EXTS)]
    pieces: list[tuple[Text, int, int, re.Match[str]]] = []
    for text in texts:
        start = -1
        head: re.Match[str] | None = None
        for i, line in enumerate(text.lines):
            found = _PIECE.match(line)
            if found is not None and start < 0:
                start, head = i, found
            elif _END.match(line) and head is not None:
                pieces.append((text, start, i, head))
                start, head = -1, None
    draws = {head.group(2) for _, _, _, head in pieces
             if _whole(head) and _DRAWS.search(head.group(4) or "")}
    parts: set[Decl] = set()
    for text, start, end, head in pieces:
        decl = Decl(text.rel, head.group(2), start + 1, start + 1, end + 1,
                    ui=head.group(2) in draws, type=True)
        graph.add(decl)
        if not _whole(head):
            parts.add(decl)
    return texts, parts


def _whole(head: "re.Match[str]") -> bool:
    """`@interface Name : Base` is the class; an implementation or a category is a part."""
    return head.group(1) == "interface" and head.group(4) is not None


def link(texts: list[Text], graph: CodeGraph, by_name: dict[str, list[Decl]]) -> None:
    """Record which types the Objective-C code names. Only types: a lower-case word in
    Objective-C is a variable or a message, never a Swift function of that name."""
    for text in texts:
        for i, line in enumerate(text.lines, 1):
            user = graph.decl_at(text.rel, i)
            if user is None:
                continue
            for m in layout.WORD.finditer(line):
                for used in by_name.get(m.group(), ()):
                    if (used.type and not (used.private and used.file != text.rel)
                            and used.name != user.name):
                        graph.link(user, i, used)

"""A code file as the Kotlin and Swift readers see it: its lines with comments and strings
blanked, how deep in brackets each line starts, and where a declaration's lines begin and
end. Nothing here knows a language."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from mobile_screen_graph.code import blank_strings, read_code

WORD = re.compile(r"[A-Za-z_]\w*")


@dataclass(slots=True)
class Text:
    rel: str
    lines: list[str]                    # comments and string contents blanked
    depth: list[tuple[int, int]]        # (braces, parentheses) open where each line starts

    def after(self, index: int) -> int:
        """How many braces are open after line `index` (counted from 0)."""
        return self.depth[index + 1][0] if index + 1 < len(self.lines) else 0


def read(path: Path, root: Path) -> Text:
    lines = blank_strings(read_code(path)).split("\n")
    depth: list[tuple[int, int]] = []
    braces = parens = 0
    for line in lines:
        depth.append((braces, parens))
        braces = max(0, braces + line.count("{") - line.count("}"))
        parens = max(0, parens + line.count("(") - line.count(")"))
    return Text(path.relative_to(root).as_posix(), lines, depth)


@dataclass(frozen=True, slots=True)
class Head:
    """A line that declares something."""

    index: int                 # its line, counted from 0
    keyword: str               # fun, class, struct, extension...
    name: str
    mods: str                  # the modifiers written before the keyword
    rest: str                  # what follows the name on the line


def heads(text: Text, level: int, first: int, last: int,
          parse: Callable[[str, int], Head | None]) -> list[Head]:
    """The declarations among lines `first` to `last` (from 0) that start `level` braces
    deep and outside any parentheses."""
    found = []
    for i in range(first, min(last, len(text.lines) - 1) + 1):
        if text.depth[i] == (level, 0) and (head := parse(text.lines[i], i)) is not None:
            found.append(head)
    return found


def lead(text: Text, index: int) -> int:
    """The first line of the declaration at `index`: the annotations right above it are
    part of it. A blank line or the arguments of an annotation do not end the run."""
    top = index
    j = index - 1
    while j >= 0:
        stripped = text.lines[j].strip()
        if stripped.startswith("@"):
            top = j
        elif stripped and text.depth[j][1] == 0 and not stripped.startswith(")"):
            break
        j -= 1
    return top


def block_end(text: Text, index: int, level: int) -> int:
    """The last line of the braced block that opens at or after line `index`, for a
    declaration `level` braces deep. A declaration with no block ends on its own line."""
    opened = False
    for j in range(index, len(text.lines)):
        after = text.after(j)
        if after > level:
            opened = True
        elif opened or "{" in text.lines[j]:
            return j
        elif j > index and text.depth[j] == (level, 0) and text.lines[j].strip():
            return j - 1
    return len(text.lines) - 1


def until_next(text: Text, found: list[Head], last: int) -> list[tuple[Head, int, int]]:
    """Each head with its first and last line (from 0): a declaration runs to the line
    before the next one starts, and the last one to `last`."""
    starts = [lead(text, h.index) for h in found]
    out = []
    for n, head in enumerate(found):
        end = starts[n + 1] - 1 if n + 1 < len(found) else last
        out.append((head, starts[n], max(end, head.index)))
    return out

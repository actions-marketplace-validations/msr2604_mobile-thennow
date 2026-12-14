"""The app's code as the finder needs it: its declarations and who names whom.

A declaration is a top-level function, type or value (and, in Swift, a type nested one
level down). Every language reader fills the same graph, so the walk and everything after
it know nothing about languages.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Decl:
    """One declaration: where it is and what the walk needs to know about it."""

    file: str                  # path from the app's code root
    name: str
    line: int                  # the line that declares it
    start: int                 # its first line (annotations above it count)
    end: int                   # its last line
    owner: str = ""            # the type it is nested in or extends; "" at the top level
    private: bool = False      # seen only inside its own file
    preview: bool = False      # preview code: never runs in the app
    ui: bool = False           # draws UI (a composable, a view, a component)
    host: bool = False         # holds the app's navigation host or its root
    type: bool = False         # a view type (Swift struct or class), not a function or value


@dataclass(frozen=True, slots=True)
class Use:
    """`user` names a declaration on `line` of its own file."""

    user: Decl
    line: int


@dataclass(slots=True)
class CodeGraph:
    """Declarations by file, and the uses between them in both directions."""

    decls: dict[str, list[Decl]] = field(default_factory=dict)
    users: dict[Decl, list[Use]] = field(default_factory=dict)
    named: dict[Decl, list[tuple[int, Decl]]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    _by_line: dict[str, list[Decl | None]] = field(default_factory=dict)

    def add(self, decl: Decl) -> None:
        self.decls.setdefault(decl.file, []).append(decl)

    def seal(self) -> None:
        """Call once every declaration is added: lets `decl_at` answer by line."""
        for file, found in self.decls.items():
            found.sort(key=lambda d: (d.start, -d.end))        # outer before inner
            by_line: list[Decl | None] = [None] * (max(d.end for d in found) + 2)
            for d in found:
                by_line[d.start:d.end + 1] = [d] * (d.end - d.start + 1)
            self._by_line[file] = by_line

    def decl_at(self, file: str, line: int) -> Decl | None:
        """The innermost declaration that holds `line` of `file`."""
        by_line = self._by_line.get(file)
        return by_line[line] if by_line and 0 < line < len(by_line) else None

    def link(self, user: Decl, line: int, used: Decl) -> None:
        """Record that `user` names `used` on `line`. The same line is recorded once."""
        if user == used:
            return
        uses = self.users.setdefault(used, [])
        use = Use(user, line)
        if use not in uses[-4:]:
            uses.append(use)
            self.named.setdefault(user, []).append((line, used))

    def named_in(self, decl: Decl, first: int, last: int) -> list[Decl]:
        """The declarations `decl` names on its lines `first` to `last`."""
        return [used for line, used in self.named.get(decl, ()) if first <= line <= last]

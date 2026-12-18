"""From a changed declaration up to the surfaces that run it.

The walk follows "who names this" one declaration at a time and stops on each path at the
first surface it meets. Preview code is never followed. A path that reaches the app's
navigation host or root without meeting a surface is the app shell: code that is on
screen whatever the destination (a top bar, a theme, a drawer).
"""

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field

from thennow.graph import CodeGraph, Decl
from thennow.surfaces import DIALOG, Surface, Surfaces

MAX_HOPS = 12
Chain = tuple[Decl, ...]


@dataclass(slots=True)
class Reach:
    """What one changed declaration leads to."""

    start: Decl
    hits: dict[Surface, Chain] = field(default_factory=dict)   # shortest chain to each
    shell: Chain | None = None

    def add(self, surfaces: Iterable[Surface], chain: Chain) -> None:
        for surface in surfaces:
            if surface not in self.hits or len(chain) < len(self.hits[surface]):
                self.hits[surface] = chain


def reach(graph: CodeGraph, surfaces: Surfaces, start: Decl, lines: Iterable[int] = (),
          past_dialogs: bool = False) -> Reach:
    """Walk up from `start`. `lines`: the changed lines inside it, which decide whether a
    change in a declaration that holds sites is in one of them or around them.
    `past_dialogs`: do not stop at dialogs and sheets (used to find where one is shown)."""
    found = Reach(start)

    def stops(decl: Decl) -> list[Surface]:
        here = surfaces.whole.get(decl, [])
        return [s for s in here if not (past_dialogs and s.kind == DIALOG)]

    if stops(start) and not past_dialogs:
        found.add(stops(start), (start,))
        # screens built on this one change with it: a surface that names it on its own
        # declaration line (`class Profile: BaseViewController`), and those built on that
        bases = [start]
        while bases:
            for use in graph.users.get(bases.pop(), ()):
                heir = use.user
                if (use.line == heir.line and not heir.preview and stops(heir)
                        and any(s not in found.hits for s in stops(heir))):
                    found.add(stops(heir), (start, heir))
                    bases.append(heir)
        return found
    changed = list(lines)
    if start in surfaces.sites and changed:
        for line in changed:
            found.add(surfaces.at(start, line), (start,))
        if all(surfaces.at(start, line) for line in changed):
            return found
    if start.host:
        found.shell = (start,)
        return found
    seen = {start}
    queue: deque[Chain] = deque([(start,)])
    while queue:
        chain = queue.popleft()
        for use in graph.users.get(chain[-1], ()):
            user = use.user
            if user.preview:
                continue
            path = (*chain, user)
            at = surfaces.at(user, use.line)
            if at:
                found.add(at, path)
                continue
            if user in seen:
                continue
            seen.add(user)
            if stops(user):
                found.add(stops(user), path)
            elif user.host:
                found.shell = found.shell or path
            elif len(path) <= MAX_HOPS:
                queue.append(path)
    return found

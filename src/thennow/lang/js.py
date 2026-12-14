"""JavaScript and TypeScript, through mobile-screen-graph's module reader: it already
knows each file's top-level declarations and what a name means through imports, aliases
and re-exports. This adds the platform: on iOS a `.android` file does not exist, and
`Row.ios.tsx` stands in for `Row.tsx`."""

import re
from pathlib import Path

from mobile_screen_graph.react_native import modules

from thennow.graph import CodeGraph, Decl

EXTS = modules.EXTS
_VARIANT = re.compile(r"\.(native|android|ios)(\.[jt]sx?)$")
_HOST = re.compile(r"\bNavigationContainer\b|\bregisterRootComponent\b|"
                   r"\bAppRegistry\s*\.\s*registerComponent\b")


def read(root: Path, graph: CodeGraph, platform: str) -> None:
    """Add the app's JavaScript and TypeScript under `root`, as `platform` runs it."""
    code = modules.read(root)
    for rel in _not_run(set(code.files), platform):
        del code.files[rel]
    decls: dict[modules.Key, Decl] = {}
    for rel, f in code.files.items():
        for name, span in f.decls.items():
            decls[rel, name] = Decl(
                rel, name, f.line(span.at), f.line(span.at), f.line(span.end),
                ui=name[:1].isupper() or name == "default",
                host=_HOST.search(f.masked, span.at, span.end) is not None)
            graph.add(decls[rel, name])
    graph.seal()
    for key, user in decls.items():
        f = code.files[key[0]]
        span = f.decls[key[1]]
        for at, used in code.names_in((key[0], span.at, span.end)):
            if used in decls:
                graph.link(user, f.line(at), decls[used])


def _not_run(files: set[str], platform: str) -> set[str]:
    """The files `platform` never runs: the other platform's, and a plain file that has a
    version for this platform (`.ios` wins over `.native`, which wins over none)."""
    other = "android" if platform == "ios" else "ios"
    out: set[str] = set()
    for rel in files:
        m = _VARIANT.search(rel)
        if m is None:
            continue
        if m.group(1) == other:
            out.add(rel)
            continue
        stem = rel[:m.start()]
        shadowed = [""] if m.group(1) == "native" else ["", ".native"]
        out |= {f"{stem}{v}{e}" for v in shadowed for e in EXTS} & files
    return out

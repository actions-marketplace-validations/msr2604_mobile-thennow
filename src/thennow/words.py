"""The words a screen shows, read from its source: what the explorer looks for.

One reading for every language. A word is either written in the code (a literal) or kept in
a string file and named by the code. String files come in a few formats (Android XML,
Flutter's ARB, JSON, Apple's .strings and .xcstrings); all become one table, key to English
text. Code names a key as a path (`R.string.saved_title`, `context.l10n.savedTitle`,
`loc.saved.title`) or as a literal (`t('saved.title')`, `"saved-title".localized`).
"""

import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from mobile_screen_graph import scan

_CODE = (".kt", ".java", ".swift", ".dart", ".js", ".jsx", ".ts", ".tsx")
_SINGLE = (".dart", ".js", ".jsx", ".ts", ".tsx")     # languages with 'text' in single quotes
_JSX = (".js", ".jsx", ".tsx")
_SKIP = {"build", "dist", "node_modules", "Pods", "Carthage", "DerivedData", "vendor"}
LONGEST = 60                                          # characters: longer text is a paragraph

_DOUBLE_QUOTED = re.compile(r'"([^"\\\n]{3,60})"')
_SINGLE_QUOTED = re.compile(r"'([^'\\\n]{3,60})'")
_JSX_TEXT = re.compile(r">\s*([A-Z][^<>{}\n]{2,60}?)\s*</")
_COMMENT = re.compile(r"/\*.*?\*/|(?<![:\"'])//[^\n]*", re.DOTALL)
_CALL = re.compile(r"\.of\([^()\n]*\)|[!?](?=\.)")      # `.of(context)!` inside a path
_PATH = re.compile(r"\b[A-Za-z_]\w*(?:\.\w+)+")
# what holds an app's strings, as code names it: R.string, l10n, loc, S, AppLocalizations
_HOLDER = re.compile(r"^(?:strings?|l10n|i18n|loc|s|\w*locali[sz]ations?|translations?)$", re.I)

_XML = re.compile(r'<string name="(\w+)"[^>]*>([^<]{1,60})</string>')
_APPLE = re.compile(r'^\s*"((?:[^"\\]|\\.)+)"\s*=\s*"((?:[^"\\]|\\.)*)"\s*;', re.M)
_ENGLISH = re.compile(r"(?:^|[_-])en(?:[_-](?:US|GB))?$", re.I)
_LOCALES = {"loc", "locale", "locales", "lang", "i18n", "l10n", "translations"}


def shown(root: Path, files: list[str], strings: dict[str, str] | None = None) -> list[str]:
    """Words the code of `files` puts on screen, in the order it names them."""
    known = strings if strings is not None else table(root)
    found: list[str] = []
    inside = root.resolve()
    for rel in files:
        path = root / rel
        # a name may come from Claude, which read a stranger's change: only the app's own
        # files are read, never a link and never a path that leads out of the folder
        if (path.is_symlink() or not path.is_file()
                or not path.resolve().is_relative_to(inside)):
            continue
        code = _COMMENT.sub("", path.read_text(encoding="utf-8", errors="ignore"))
        found += _named(code, known)
        literals = _DOUBLE_QUOTED.findall(code)
        if path.suffix in _SINGLE:
            literals += _SINGLE_QUOTED.findall(code)
        for text in (t.strip() for t in literals):
            if text in known:
                found.append(known[text])
            elif _reads_like_text(text):
                found.append(text)
        if path.suffix in _JSX:
            found += _JSX_TEXT.findall(code)
    return list(dict.fromkeys(found))


def _named(code: str, known: dict[str, str]) -> Iterator[str]:
    """The texts of the keys that `code` names as a path."""
    for m in _PATH.finditer(_CALL.sub("", code)):
        parts = m.group().split(".")
        for at in range(1, len(parts)):
            if _HOLDER.match(parts[at - 1]) and ".".join(parts[at:]) in known:
                yield known[".".join(parts[at:])]
                break


def _reads_like_text(text: str) -> bool:
    """Two letters in a row, and not an id, a path, a URL or a format."""
    return bool(re.match(r"[\w“]", text) and re.search(r"[A-Za-z]{2}", text)
                and not re.search(r"[/\\.:_]\w|://|^[\w-]+$|\$\{", text))


# ---- string files ------------------------------------------------------------------------------
def table(root: Path) -> dict[str, str]:
    """Every string key under `root` and its English text. The first file to name a key
    wins; a file that cannot be read is left out."""
    out: dict[str, str] = {}
    for path in _files(root):
        for key, text in _entries(path):
            if 0 < len(text) <= LONGEST:
                out.setdefault(key, text)
    return out


def _entries(path: Path) -> list[tuple[str, str]]:
    folder, stem = path.parent.name, path.stem
    if path.name == "strings.xml" and folder == "values":
        return [(k, v.replace("\\'", "'")) for k, v in _XML.findall(_text(path))]
    if path.suffix == ".strings" and folder in ("en.lproj", "Base.lproj"):
        return _APPLE.findall(_text(path))
    if path.suffix == ".arb" and _ENGLISH.search(stem):
        return [(k, v) for k, v in _json(path).items()
                if isinstance(v, str) and not k.startswith("@")]
    if path.suffix == ".xcstrings":
        strings = _json(path).get("strings")
        return [(k, _apple_english(k, v)) for k, v in strings.items()] \
            if isinstance(strings, dict) else []
    if path.suffix == ".json" and (
            (_ENGLISH.search(stem) and folder.lower() in _LOCALES)
            or (_ENGLISH.search(folder) and path.parent.parent.name.lower() in _LOCALES)):
        return list(_flat(_json(path)))
    return []


def _apple_english(key: str, entry: Any) -> str:
    """An .xcstrings entry: its English text, or the key, which is the text by default."""
    try:
        return str(entry["localizations"]["en"]["stringUnit"]["value"])
    except (KeyError, TypeError):
        return key


def _flat(data: dict[str, Any], above: str = "") -> Iterator[tuple[str, str]]:
    for key, value in data.items():
        if isinstance(value, str):
            yield above + key, value
        elif isinstance(value, dict):
            yield from _flat(value, f"{above}{key}.")


def _json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(_text(path))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _text(path: Path) -> str:
    raw = path.read_bytes()
    code = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"     # old .strings
    return raw.decode(code, errors="ignore")


# ---- files ---------------------------------------------------------------------------------------
def files_named(root: Path, name: str) -> list[str]:
    """Code files named after a screen, however the language writes file names:
    `WalletDetailsScreen` -> WalletDetails.kt, wallet_details_page.dart, wallet-details.tsx."""
    stem = _plain(re.sub(r"(?:NavKey|Key|Route|Destination|Screen|View|Controller|Page)$", "",
                         name))
    if len(stem) < 3:
        return []
    found = [p.relative_to(root) for p in _files(root)
             if p.suffix in _CODE and _plain(p.stem).startswith(stem)
             and not scan.skipped(str(p.relative_to(root)))]
    # the nearest names first: BookmarksScreen before BookmarksBaselineProfile
    return [str(p) for p in sorted(found, key=lambda p: (len(_plain(p.stem)), str(p)))[:6]]


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _files(root: Path) -> Iterator[Path]:
    """The files under `root` that are the project's own, in a fixed order. Links are not
    followed: a change could point one at any file of this machine."""
    for folder, below, names in os.walk(root):
        below[:] = sorted(d for d in below if d not in _SKIP and not d.startswith("."))
        for name in sorted(names):
            path = Path(folder) / name
            if not path.is_symlink():
                yield path

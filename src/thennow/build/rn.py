"""Preparing a React Native app for a Gradle build.

A debug build of a React Native app loads its JavaScript from a Metro server on the
developer's machine. thennow runs no Metro: it installs the project's packages, writes a
production bundle (`--dev false`) into the Android assets, and builds the debug variant.
With no Metro to reach, the app loads that bundle, and `__DEV__` is false, so no
developer warnings cover the screen.

All of this runs in thennow's own copy of the repository, never in the user's checkout.
"""

import hashlib
import os
import subprocess
import time
from pathlib import Path

from mobile_screen_graph import SetupError

INSTALL_TIMEOUT = 20 * 60
BUNDLE_TIMEOUT = 15 * 60
_ENTRIES = ("index.android.js", "index.js", "index.ts", "index.tsx")
_ASSETS = Path("android/app/src/main/assets")
_LOCKS = ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb")
_STAMP = "node_modules/.thennow-lock"


def android_root(root: Path) -> Path:
    """The Gradle project of a React Native app: its `android` folder."""
    android = root / "android"
    if not (android / "gradlew").exists():
        raise SetupError("this React Native app has no android/gradlew")
    return android


def install_command(root: Path) -> list[str]:
    """The project's own package manager, chosen by its lock file."""
    if (root / "package-lock.json").exists():
        return ["npm", "ci", "--no-audit", "--no-fund"]
    if (root / "yarn.lock").exists():
        return ["corepack", "yarn", "install", "--immutable"] if (root / ".yarnrc.yml").exists() \
            else ["npx", "--yes", "yarn@1", "install", "--frozen-lockfile"]
    if (root / "pnpm-lock.yaml").exists():
        return ["corepack", "pnpm", "install", "--frozen-lockfile"]
    if (root / "bun.lock").exists() or (root / "bun.lockb").exists():
        return ["bun", "install", "--frozen-lockfile"]
    raise SetupError("the React Native app has no lock file (package-lock.json, yarn.lock, "
                     "pnpm-lock.yaml or bun.lock), so its packages cannot be installed as "
                     "the project pins them")


def lock_hash(root: Path) -> str:
    """What the installed packages were installed from: the lock file's hash. Packages are
    installed again only when it changes (base and head can pin different ones)."""
    digest = hashlib.sha256()
    for name in _LOCKS:
        if (root / name).is_file():
            digest.update(name.encode() + b"\0" + (root / name).read_bytes())
    return digest.hexdigest()


def entry(root: Path) -> str:
    """The JavaScript entry file."""
    for name in _ENTRIES:
        if (root / name).exists():
            return name
    raise SetupError("no JavaScript entry file was found (index.js or index.tsx)")


def bundle_command(root: Path, assets: Path) -> list[str]:
    return ["npx", "react-native", "bundle", "--platform", "android", "--dev", "false",
            "--entry-file", entry(root),
            "--bundle-output", str(root / _ASSETS / "index.android.bundle"),
            "--assets-dest", str(assets)]


def prepare(root: Path, log: Path) -> float:
    """Install packages and write the bundle. Returns the seconds it took."""
    started = time.monotonic()
    stamp = lock_hash(root)
    if not (root / _STAMP).is_file() or (root / _STAMP).read_text() != stamp:
        _run(install_command(root), root, log, INSTALL_TIMEOUT, "installing packages")
        (root / _STAMP).write_text(stamp)
    (root / _ASSETS).mkdir(parents=True, exist_ok=True)
    res = root / "android/app/src/main/res"
    _run(bundle_command(root, res), root, log, BUNDLE_TIMEOUT, "bundling the JavaScript")
    return round(time.monotonic() - started, 1)


def _run(cmd: list[str], cwd: Path, log: Path, timeout: int, what: str) -> None:
    env = {**os.environ, "CI": "1"}
    with log.open("a", encoding="utf-8") as out:
        out.write(f"$ {' '.join(cmd)}\n")
        out.flush()
        try:
            done = subprocess.run(cmd, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT,
                                  timeout=timeout, check=False)
        except FileNotFoundError as err:
            raise SetupError(f"{what} needs {cmd[0]}, which is not installed") from err
        except subprocess.TimeoutExpired as err:
            raise SetupError(f"{what} took over {timeout // 60} minutes; see {log}") from err
    if done.returncode:
        raise SetupError(f"{what} failed; see {log}")

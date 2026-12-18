"""Preparing a React Native app for a Gradle or xcodebuild build.

A debug build of a React Native app loads its JavaScript from a Metro server on the
developer's machine. thennow runs no Metro: it installs the project's packages, writes a
production bundle (`--dev false`), and builds the debug variant. With no Metro to reach,
the app loads that bundle, and `__DEV__` is false, so no developer warnings cover the
screen.

On Android the bundle goes into the assets before the Gradle build. On iOS the pods are
installed first (again only when the lock files change), the Debug app is built for the
simulator, and the bundle is written into the built app as `main.jsbundle`, the file a
debug app falls back to when no Metro answers. The app is then signed again to run locally.

All of this runs in thennow's own copy of the repository, never in the user's checkout.
"""

import hashlib
import json
import subprocess
import time
from pathlib import Path

from mobile_screen_graph import SetupError

from thennow.build.env import environment

INSTALL_TIMEOUT = 20 * 60
BUNDLE_TIMEOUT = 15 * 60
_ENTRIES = ("index.js", "index.ts", "index.tsx")
_ASSETS = Path("android/app/src/main/assets")
_LOCKS = ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb")
_STAMP = "node_modules/.thennow-lock"
_POD_STAMP = "ios/Pods/.thennow-lock"


def android_root(root: Path) -> Path:
    """The Gradle project of a React Native app: its `android` folder."""
    android = root / "android"
    if not (android / "gradlew").exists():
        raise SetupError("this React Native app has no android/gradlew" + _expo(root, "android"))
    return android


def ios_root(root: Path) -> Path:
    """The Xcode side of a React Native app: its `ios` folder, with a Podfile."""
    ios = root / "ios"
    if not (ios / "Podfile").exists():
        raise SetupError("this React Native app has no ios/Podfile" + _expo(root, "ios"))
    return ios


def _expo(root: Path, platform: str) -> str:
    """An Expo app makes its native folders when asked: say how."""
    try:
        package = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if "expo" not in {**package.get("dependencies", {}), **package.get("devDependencies", {})}:
        return ""
    return (f". It is an Expo app: give --setup \"npm ci && npx expo prebuild --platform "
            f"{platform} --no-install\" to make that folder first")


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


def entry(root: Path, platform: str = "android") -> str:
    """The JavaScript entry file (`index.<platform>.js` when the app has one)."""
    for name in (f"index.{platform}.js", *_ENTRIES):
        if (root / name).exists():
            return name
    raise SetupError("no JavaScript entry file was found (index.js or index.tsx)")


def bundle_command(root: Path, assets: Path, platform: str = "android",
                   output: Path | None = None) -> list[str]:
    out = output or root / _ASSETS / "index.android.bundle"
    return ["npx", "react-native", "bundle", "--platform", platform, "--dev", "false",
            "--entry-file", entry(root, platform), "--bundle-output", str(out),
            "--assets-dest", str(assets)]


def install(root: Path, log: Path) -> None:
    """Install the project's packages, unless they were installed from this lock file."""
    stamp = lock_hash(root)
    if not (root / _STAMP).is_file() or (root / _STAMP).read_text() != stamp:
        # `pod install` may write into the packages (a framework a Podfile unpacks there):
        # with new packages it has to run again, whatever the pods' own lock file says
        (root / _POD_STAMP).unlink(missing_ok=True)
        _run(install_command(root), root, log, INSTALL_TIMEOUT, "installing packages")
        (root / _STAMP).write_text(stamp)


def prepare(root: Path, log: Path) -> float:
    """Install packages and write the Android bundle. Returns the seconds it took."""
    started = time.monotonic()
    install(root, log)
    (root / _ASSETS).mkdir(parents=True, exist_ok=True)
    res = root / "android/app/src/main/res"
    _run(bundle_command(root, res), root, log, BUNDLE_TIMEOUT, "bundling the JavaScript")
    return round(time.monotonic() - started, 1)


def prepare_ios(root: Path, log: Path) -> float:
    """Install packages and pods for an iOS build. Returns the seconds it took."""
    started = time.monotonic()
    install(root, log)
    ios = ios_root(root)
    stamp = hashlib.sha256(lock_hash(root).encode() + _read(ios / "Podfile.lock")
                           + _read(ios / "Podfile")).hexdigest()
    if not (root / _POD_STAMP).is_file() or (root / _POD_STAMP).read_text() != stamp:
        _run(["pod", "install"], ios, log, INSTALL_TIMEOUT, "installing the pods")
        (root / _POD_STAMP).write_text(stamp)
    return round(time.monotonic() - started, 1)


def bundle_ios(root: Path, app: Path, log: Path) -> float:
    """Write the production bundle and its images into the built `app`, then sign it
    again to run locally, keeping its entitlements. Returns the seconds it took."""
    started = time.monotonic()
    cmd = bundle_command(root, app, "ios", app / "main.jsbundle")
    _run(cmd, root, log, BUNDLE_TIMEOUT, "bundling the JavaScript")
    _run(["codesign", "--force", "--sign", "-", "--preserve-metadata=entitlements",
          str(app)], root, log, 300, "signing the app")
    return round(time.monotonic() - started, 1)


def _read(path: Path) -> bytes:
    return path.read_bytes() if path.is_file() else b""


def _run(cmd: list[str], cwd: Path, log: Path, timeout: int, what: str) -> None:
    env = {**environment(), "CI": "1"}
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

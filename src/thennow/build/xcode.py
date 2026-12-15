"""Building an iOS app for the simulator with xcodebuild.

thennow builds in its own copy of the repository (`workspace.py`) with its own derived
data, so base and head share one incremental build. No team or certificate is needed: the
build is signed to run locally ("-"), which keeps the app's entitlements (app groups) so
apps that use them start on the simulator.
"""

import json
import plistlib
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from mobile_screen_graph import SetupError

from thennow.build.env import environment

BUILD_TIMEOUT = 60 * 60
_NOT_APP = ("Tests", "Test", "Widget", "Extension", "Stickers", "Intents", "Clip", "Watch",
            "Mocks", "Kit", "Localizations", "Update ", "Performance")


@dataclass(frozen=True, slots=True)
class App:
    path: Path
    bundle_id: str
    scheme: str
    seconds: float = 0.0


def container(root: Path) -> Path:
    """The workspace (preferred, it knows the pods) or project at the top of `root`."""
    spaces = sorted(root.glob("*.xcworkspace"))
    if spaces:
        return spaces[0]
    projects = sorted(root.glob("*.xcodeproj"))
    if not projects:
        projects = sorted(root.glob("*/*.xcodeproj"))
    if not projects:
        raise SetupError("no Xcode project or workspace was found")
    return projects[0]


def scheme(where: Path) -> str:
    """The app's scheme: the one named like the project, else the only one that does not
    look like tests, a widget or a library."""
    flag = "-workspace" if where.suffix == ".xcworkspace" else "-project"
    out = subprocess.run(["xcodebuild", "-list", "-json", flag, str(where)],
                         capture_output=True, text=True, timeout=300, check=False).stdout
    try:
        data = json.loads(out)
    except ValueError:
        raise SetupError(f"xcodebuild could not list the schemes of {where.name}") from None
    names: list[str] = (data.get("workspace") or data.get("project") or {}).get("schemes", [])
    if where.stem in names:
        return where.stem
    apps = [n for n in names if not any(word in n for word in _NOT_APP)]
    if len(apps) == 1:
        return apps[0]
    raise SetupError(f"could not tell the app's scheme among: {', '.join(names) or 'none'}. "
                     "Name it in thennow.yml as `scheme:`")


def build(root: Path, derived: Path, log: Path, name: str = "",
          extra: Sequence[str] = ()) -> App:
    """Build the app's scheme for the simulator (Debug, arm64) and return the .app. `extra`:
    more arguments for xcodebuild, such as NAME=value build settings."""
    where = container(root)
    name = name or scheme(where)
    flag = "-workspace" if where.suffix == ".xcworkspace" else "-project"
    cmd = ["xcodebuild", flag, str(where), "-scheme", name, "-configuration", "Debug",
           "-sdk", "iphonesimulator", "-destination", "generic/platform=iOS Simulator",
           "-derivedDataPath", str(derived), "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES",
           "CODE_SIGN_IDENTITY=-", "CODE_SIGN_STYLE=Manual", "DEVELOPMENT_TEAM=",
           "PROVISIONING_PROFILE_SPECIFIER=", "COMPILER_INDEX_STORE_ENABLE=NO", *extra, "build"]
    started = time.monotonic()
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as out:
        try:
            done = subprocess.run(cmd, cwd=root, env=environment(), stdout=out,
                                  stderr=subprocess.STDOUT,
                                  timeout=BUILD_TIMEOUT, check=False)
        except subprocess.TimeoutExpired:
            raise SetupError(f"the {name} build took longer than {BUILD_TIMEOUT // 60} "
                             "min") from None
    if done.returncode:
        lines = log.read_text(encoding="utf-8", errors="ignore").splitlines()
        errors = [line for line in lines if " error: " in line][:8] or lines[-15:]
        raise SetupError(f"the {name} build failed ({log}):\n" + "\n".join(errors))
    return _app(derived, name, time.monotonic() - started)


def _app(derived: Path, name: str, seconds: float) -> App:
    return app_in(derived / "Build" / "Products" / "Debug-iphonesimulator", name, seconds)


def app_in(products: Path, name: str, seconds: float) -> App:
    """The app (not an extension) built into `products`, the one named `name` if any."""
    apps = []
    for app in sorted(products.glob("*.app")):
        info = app / "Info.plist"
        if not info.exists():
            continue
        with info.open("rb") as f:
            data = plistlib.load(f)
        if data.get("CFBundlePackageType", "APPL") == "APPL" and data.get("CFBundleIdentifier"):
            apps.append((app, str(data["CFBundleIdentifier"])))
    named = [a for a in apps if a[0].stem == name] or apps
    if not named:
        raise SetupError(f"the build finished but no app was found under {products}")
    return App(named[0][0], named[0][1], name, round(seconds, 1))


def url_schemes(app: Path) -> list[str]:
    """The URL schemes the app answers (its deep links start with these)."""
    with (app / "Info.plist").open("rb") as f:
        data = plistlib.load(f)
    return [s for entry in data.get("CFBundleURLTypes", [])
            for s in entry.get("CFBundleURLSchemes", [])]

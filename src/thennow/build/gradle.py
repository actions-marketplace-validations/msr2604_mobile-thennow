"""Building one variant of one Android app module with the project's own Gradle wrapper.

thennow builds in its own copy of the repository (`workspace.py`), never in the user's
checkout. The variant is the demo one when the project has a demo flavor, because that one
needs no sign-in (R13); `thennow.yml` can name another.
"""

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from mobile_screen_graph import SetupError

_APP_PLUGIN = re.compile(r"(?:com\.android\.application|[\w.]*android[.-]application)\b"
                         r"(?![.-](?:compose|flavors|jacoco|firebase))")
_DEMO_FLAVOR = re.compile(r"""\bdemo\s*\(|create\(\s*["']demo["']|\bdemo\s*\{""")
BUILD_TIMEOUT = 45 * 60


@dataclass(frozen=True, slots=True)
class Apk:
    path: Path
    package: str
    variant: str
    seconds: float = 0.0


def app_module(root: Path) -> str:
    """The Gradle path of the app module: `app` when it is one, else the only module
    that applies the Android application plugin."""
    found = []
    for script in sorted(root.glob("**/build.gradle*")):
        rel = script.parent.relative_to(root)
        if any(part.startswith(".") or part in {"build", "build-logic", "buildSrc"}
               for part in rel.parts) or rel == Path():
            continue
        head = script.read_text(encoding="utf-8", errors="ignore")[:4000]
        if _APP_PLUGIN.search(head):
            found.append(":" + ":".join(rel.parts))
    if ":app" in found:
        return ":app"
    if len(found) == 1:
        return found[0]
    if not found:
        raise SetupError("no Android app module was found (a build file that applies "
                         "com.android.application)")
    raise SetupError("several app modules were found: " + ", ".join(found)
                     + ". Name one in thennow.yml as `module:`")


def variant(root: Path) -> str:
    """`demoDebug` when the project declares a demo flavor, else `debug`."""
    for script in [*root.glob("*/build.gradle*"), *root.glob("build-logic/**/*.kt"),
                   *root.glob("buildSrc/**/*.kt")]:
        if _DEMO_FLAVOR.search(script.read_text(encoding="utf-8", errors="ignore")):
            return "demoDebug"
    return "debug"


def java_home() -> str:
    if os.environ.get("JAVA_HOME"):
        return os.environ["JAVA_HOME"]
    for version in ("17", "21", "17+"):
        done = subprocess.run(["/usr/libexec/java_home", "-v", version], capture_output=True,
                              text=True, check=False)
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout.strip()
    raise SetupError("no JDK 17 or newer was found: install one, or set JAVA_HOME")


def build(root: Path, module: str, name: str, sdk: Path, log: Path) -> Apk:
    """Run `gradlew <module>:assemble<Variant>` in `root` and return the APK."""
    gradlew = root / "gradlew"
    if not gradlew.exists():
        raise SetupError("the project has no Gradle wrapper (gradlew)")
    task = f"{module}:assemble{name[:1].upper()}{name[1:]}"
    env = {**os.environ, "ANDROID_HOME": str(sdk), "JAVA_HOME": java_home()}
    started = time.monotonic()
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as out:
        try:
            done = subprocess.run([str(gradlew), "--console=plain", task], cwd=root, env=env,
                                  stdout=out, stderr=subprocess.STDOUT, timeout=BUILD_TIMEOUT,
                                  check=False)
        except subprocess.TimeoutExpired:
            raise SetupError(f"{task} took longer than {BUILD_TIMEOUT // 60} min") from None
    if done.returncode:
        tail = log.read_text(encoding="utf-8", errors="ignore").strip().splitlines()[-15:]
        raise SetupError(f"{task} failed. Last lines of {log}:\n" + "\n".join(tail))
    return _apk(root, module, name, time.monotonic() - started)


def _apk(root: Path, module: str, name: str, seconds: float) -> Apk:
    outputs = root.joinpath(*module.strip(":").split(":")) / "build" / "outputs" / "apk"
    for meta in outputs.glob("**/output-metadata.json"):
        data = json.loads(meta.read_text(encoding="utf-8"))
        if data.get("variantName") != name:
            continue
        files = [e["outputFile"] for e in data.get("elements", []) if e.get("outputFile")]
        if files:
            return Apk(meta.parent / files[0], data["applicationId"], name, round(seconds, 1))
    raise SetupError(f"the build finished but no {name} APK was found under {outputs}")

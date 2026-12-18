"""The app at each commit: given, kept from an earlier run, or built now."""

import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from mobile_screen_graph import SetupError

from thennow import apps
from thennow.build.env import environment
from thennow.options import Options
from thennow.verdict import Run
from thennow.workspace import Workspace

SETUP_SECONDS = 1200


class Builds:
    def __init__(self, ws: Workspace, options: Options, log: Callable[[str], None]) -> None:
        self.ws, self.options, self.log = ws, options, log

    def get(self, run: Run, kind: apps.Kind, subdir: str, folder: Path,
            sides: tuple[str, ...] = ("base", "head")) -> list[Path]:
        """The app for each side, and `run.app` and `run.variant` set from it. The source
        is checked out even when nothing is built, so thennow's copy ends at the last side
        (the explorer reads the screens' words from it)."""
        if self.options.apks is not None:
            return self._given(run, kind, sides)
        out = []
        slot = kind.slot + self.options.build_tag(subdir)
        for side in sides:
            commit = run.base if side == "base" else run.head
            src = self.ws.checkout(commit)
            root = src / subdir if subdir else src
            kept = self.ws.cached(commit, slot, kind.ext)
            if kept is not None:
                path, meta = kept
                self.log(f"{side}: cached build of {commit[:10]}")
                run.seconds[f"build_{side}"] = 0.0
            else:
                self._setup(src, kind.env(root) if self.options.setup else None)
                self.log(f"{side}: building the app at {commit[:10]}")
                built = kind.build(root, folder / f"build-{side}.log",
                                   list(self.options.build_args))
                meta = {"package": built.app, "variant": built.variant}
                began = time.monotonic()
                path = self.ws.keep(commit, slot, built.path, meta, built.finish)
                run.seconds[f"build_{side}"] = round(
                    built.seconds + time.monotonic() - began, 1)
            run.app, run.variant = meta["package"], meta["variant"]
            out.append(path)
        return out

    def _given(self, run: Run, kind: apps.Kind, sides: tuple[str, ...]) -> list[Path]:
        """Apps built elsewhere, for example by the project's own CI job: nothing is built,
        so neither a JDK nor the project's build tools are needed."""
        given = dict(zip(("base", "head"), self.options.apks or (), strict=False))
        out, names = [], []
        for side in sides:
            path = given[side].resolve()
            if not path.is_file():
                raise SetupError(f"the {side} APK {path} does not exist")
            names.append(kind.app_of(path))
            run.seconds[f"build_{side}"] = 0.0
            self.log(f"{side}: given APK {path.name}")
            out.append(path)
        if len(set(names)) > 1:
            raise SetupError(f"the two APKs are different apps: {names[0]} and {names[1]}")
        run.app, run.variant = names[-1], "given"
        self.ws.checkout(run.head)          # the explorer reads the screens' words from it
        return out

    def _setup(self, src: Path, env: dict[str, str] | None) -> None:
        """The project's own command that prepares a fresh copy for building."""
        if not self.options.setup:
            return
        done = subprocess.run(["/bin/sh", "-c", self.options.setup], cwd=src,
                              capture_output=True, text=True, timeout=SETUP_SECONDS,
                              check=False, env=env or environment())
        if done.returncode:
            tail = (done.stdout + done.stderr).strip()[-600:]
            raise SetupError(f"the setup command failed: {tail}")

"""One whole run: find the screens, build both versions, record each journey on both,
compare, stitch, then hand the result to a publisher (section 2).

Code decides what to record; replays do the driving; the model only finds a path that no
earlier run saved (section 12). Everything the run learns goes into one JSON report, and the
PR comment and the local HTML page are rendered from it.
"""

import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from journey_core.errors import DeviceError
from journey_core.llm import LLM, ClaudeCodeLLM
from mobile_screen_graph import SetupError

from thennow import __version__, finder, media, regions
from thennow.build import flutter, gradle, rn, xcode
from thennow.device.android import Emulator, sdk_root
from thennow.device.ios import Simulator
from thennow.reach import Explorer, Found, Goal, Runner, Step, related_files, string_table, texts
from thennow.report import Pick, PrClass, Report
from thennow.workspace import Workspace

SCHEMA = 1
STATUS_BAR = {"android": 0.035, "ios": 0.065}   # its share of the screen's height
REACT_NATIVE = "react-native"
FLUTTER = "flutter"
LAUNCH_EXTRA = 10.0       # more seconds the first screen may take to stop moving
FLUTTER_BOOT = 20.0       # seconds a Flutter debug app may take to draw its first frame
MODEL = os.environ.get("THENNOW_MODEL", "claude-sonnet-5-5")
_LATER = {"sign_in": "needs sign-in", "internal": "developer screen",
          "safety": "behind a step a test never takes"}

# journey statuses
CHANGED, SAME, NOT_COMPARED = "changed", "no visible change", "not compared"
NEEDS_SIGN_IN, NOT_REACHED, NEW = "needs sign-in", "could not reach", "new on head"


@dataclass(slots=True)
class Journey:
    name: str
    kind: str = "screen"
    why: str = ""                         # why it was picked, in words
    chain: list[str] = field(default_factory=list)
    file: str = ""                        # where the screen is defined
    status: str = NOT_COMPARED
    how: str = ""                         # launch, saved, explorer
    steps: list[dict[str, Any]] = field(default_factory=list)
    detail: str = ""                      # what failed, or the state a change may need
    shots: int = 0                        # screenshot pairs compared
    differ: list[int] = field(default_factory=list)   # steps whose screenshots differ
    moving: list[int] = field(default_factory=list)   # steps whose screen never settled
    noisy: list[int] = field(default_factory=list)    # steps that change by themselves
    boxes: dict[str, list[list[int]]] = field(default_factory=dict)   # step: x0 y0 x1 y1
    masked: dict[str, float] = field(default_factory=dict)   # step: share left out as noise
    files: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class Run:
    id: str
    repo: str
    base: str
    head: str
    platform: str
    framework: str
    pr: int | None = None
    title: str = ""
    pr_class: str = PrClass.NONE.value
    journeys: list[Journey] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)        # picks not recorded, and why
    notes: list[str] = field(default_factory=list)
    app: str = ""
    variant: str = ""
    seconds: dict[str, float] = field(default_factory=dict)
    model_calls: int = 0
    version: str = __version__

    def to_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA, **asdict(self)}


def run_id(head: str) -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + head[:7]


class Recorder:
    """Runs the pipeline for one diff, on an Android emulator or an iOS simulator. `llm`
    is made only when a path is missing, so a run with saved paths uses no model at all.
    `setup`: the project's own command that prepares a fresh copy for building.
    `noise`: record the base build a second time; what differs between the two base
    recordings (a clock, a live feed) is left out of the comparison."""

    def __init__(self, home: Path, repo: Path, log: Callable[[str], None] = print,
                 llm: LLM | None = None, avd: str = "", setup: str = "",
                 noise: bool = True) -> None:
        self.home = home
        self.ws = Workspace(home, repo)
        self.log = log
        self._llm = llm
        self.avd = avd
        self.setup = setup
        self.noise = noise                    # record base twice to find what moves alone
        self.budget = [20]                    # model calls left; see reach.MAX_CALLS
        self.code = self.ws.src               # the app's folder in the copy (subdir)

    @property
    def llm(self) -> LLM:
        if self._llm is None:
            self._llm = ClaudeCodeLLM(MODEL, "low")
        return self._llm

    def record(self, base: str, head: str, platform: str = "", framework: str = "",
               subdir: str = "", pr: int | None = None, title: str = "") -> tuple[Run, Path]:
        started = time.monotonic()
        report = finder.find_in_repo(self.ws.repo, base, head, platform, framework, subdir)
        run = Run(run_id(report.head), str(self.ws.repo), report.base, report.head,
                  report.platform, report.framework, pr, title, report.pr_class.value)
        folder = self.home / "runs" / run.id
        folder.mkdir(parents=True, exist_ok=True)
        run.seconds["find"] = report.seconds
        self.code = self.ws.src / subdir if subdir else self.ws.src
        run.journeys = self._plan(report, run)
        self.log(f"{report.pr_class.value}: {len(run.journeys)} journeys to record")
        if not any(j.status == NOT_COMPARED for j in run.journeys):
            self._save(run, folder)
            return run, folder
        device: Device
        if report.platform == "ios":
            base_apk, head_apk = self._build_ios(run, report.framework, subdir, folder)
            device = Simulator()
        else:
            sdk = sdk_root()
            if sdk is None:
                raise SetupError("the Android SDK was not found: set ANDROID_HOME")
            base_apk, head_apk = self._build(run, report, subdir, sdk, folder)
            device = Emulator(self.avd)
        try:
            t = time.monotonic()
            device.start()
            device.prepare()
            run.seconds["device"] = round(time.monotonic() - t, 1)
            t = time.monotonic()
            self._both(run, device, base_apk, head_apk, folder)
            run.seconds["record"] = round(time.monotonic() - t, 1)
        finally:
            device.uninstall(run.app)
            device.shutdown()
        t = time.monotonic()
        for journey in run.journeys:
            self._stitch(journey, folder)
        run.seconds["stitch"] = round(time.monotonic() - t, 1)
        run.seconds["total"] = round(time.monotonic() - started, 1)
        run.model_calls = 20 - self.budget[0]
        self._save(run, folder)
        return run, folder

    # ---- what to record --------------------------------------------------------------
    def _plan(self, report: Report, run: Run) -> list[Journey]:
        journeys = []
        for pick in report.picks:
            why = _why(pick)
            if pick.scope in _LATER:
                status = NEEDS_SIGN_IN if pick.scope == "sign_in" else NOT_REACHED
                journeys.append(Journey(pick.name, pick.kind, why, pick.chain, pick.file,
                                        status, detail=_LATER[pick.scope]))
                continue
            journeys.append(Journey(pick.name, pick.kind, why, pick.chain, pick.file))
        if not journeys and report.pr_class in (PrClass.SHELL, PrClass.NO_SOURCE):
            why = ("the change is in the app shell" if report.pr_class is PrClass.SHELL
                   else "a dependency or resource changed")
            journeys.append(Journey("App start", "screen", why, how="launch"))
        run.notes += report.hints + report.notes
        return journeys

    # ---- builds ------------------------------------------------------------------------
    def _build(self, run: Run, report: Report, subdir: str, sdk: Path,
               folder: Path) -> tuple[Path, Path]:
        out = []
        for side, commit in (("base", run.base), ("head", run.head)):
            src = self._checkout(commit, subdir, report.framework)
            app = src / subdir if subdir else src
            if report.framework == FLUTTER:
                name = "flutter-profile"
            else:
                root = rn.android_root(app) if report.framework == REACT_NATIVE else app
                name = gradle.variant(root, gradle.app_module(root))
            cached = self.ws.cached(commit, name)
            if cached is not None:
                apk, meta = cached
                self.log(f"{side}: cached build of {commit[:10]}")
                run.seconds[f"build_{side}"] = 0.0
            else:
                log = folder / f"build-{side}.log"
                if report.framework == FLUTTER:
                    self.log(f"{side}: building the Flutter app (profile) at {commit[:10]}")
                    built = flutter.build(app, sdk, log)
                else:
                    if report.framework == REACT_NATIVE:
                        self.log(f"{side}: installing packages and bundling the JavaScript")
                        run.seconds[f"js_{side}"] = rn.prepare(app, folder / f"js-{side}.log")
                    self.log(f"{side}: building {name} at {commit[:10]}")
                    built = gradle.build(root, gradle.app_module(root), name, sdk, log)
                meta = {"package": built.package, "variant": built.variant}
                apk = self.ws.keep(commit, name, built.path, meta)
                run.seconds[f"build_{side}"] = built.seconds
            run.app, run.variant = meta["package"], meta["variant"]
            out.append(apk)
        return out[0], out[1]

    def _build_ios(self, run: Run, framework: str, subdir: str,
                   folder: Path) -> tuple[Path, Path]:
        out = []
        for side, commit in (("base", run.base), ("head", run.head)):
            cached = self.ws.cached(commit, "sim-debug", ".app")
            if cached is not None:
                app, meta = cached
                self.log(f"{side}: cached build of {commit[:10]}")
                run.seconds[f"build_{side}"] = 0.0
            else:
                src = self._checkout(commit, subdir, framework)
                root = src / subdir if subdir else src
                log = folder / f"build-{side}.log"
                js = folder / f"js-{side}.log"
                seconds = 0.0
                if framework == REACT_NATIVE:
                    self.log(f"{side}: installing packages and pods at {commit[:10]}")
                    seconds += rn.prepare_ios(root, js)
                self.log(f"{side}: building for the simulator at {commit[:10]}")
                if framework == FLUTTER:
                    built = flutter.build_ios(root, log)
                else:
                    xroot = rn.ios_root(root) if framework == REACT_NATIVE else root
                    built = xcode.build(xroot, self.ws.work / "derived", log)
                meta = {"package": built.bundle_id, "variant": f"{built.scheme} Debug"}
                app = self.ws.keep(commit, "sim-debug", built.path, meta)
                if framework == REACT_NATIVE:
                    # into the kept copy: a bundle left in Xcode's own output would be
                    # seen by the next build's scripts (a source map upload, say)
                    seconds += rn.bundle_ios(root, app, js)
                run.seconds[f"build_{side}"] = round(built.seconds + seconds, 1)
            run.app, run.variant = meta["package"], meta["variant"]
            out.append(app)
        return out[0], out[1]

    def _checkout(self, commit: str, app: str = "", framework: str = "") -> Path:
        """The source at `commit`, prepared by the project's setup command. For a Flutter
        app the setup runs with the Flutter the project pins first on PATH."""
        src = self.ws.checkout(commit)
        if self.setup:
            env = None
            if framework == FLUTTER:
                root = src / app if app else src
                env = flutter.environment(flutter.tool(*flutter.pinned(root)))
            done = subprocess.run(["/bin/sh", "-c", self.setup], cwd=src, capture_output=True,
                                  text=True, timeout=1200, check=False, env=env)
            if done.returncode:
                tail = (done.stdout + done.stderr).strip()[-600:]
                raise SetupError(f"the setup command failed: {tail}")
        return src

    # ---- the device part -----------------------------------------------------------------
    def _both(self, run: Run, device: "Device", base_apk: Path, head_apk: Path,
              folder: Path) -> None:
        todo = [j for j in run.journeys if j.status == NOT_COMPARED]
        # A Flutter debug build (the only kind the iOS simulator runs) takes seconds to
        # draw its first frame; until then the launch screen shows.
        boot = FLUTTER_BOOT if run.platform == "ios" and run.framework == FLUTTER else 0.0
        strings = string_table(self.code)
        shots: dict[str, list[tuple[bytes, bool]]] = {}
        noise: dict[str, list[tuple[bytes, bool]]] = {}
        device.uninstall(run.app)
        device.install(base_apk)
        runner = Runner(device.phone, opener=lambda url: device.open_url(url, run.app))
        for journey in todo:
            found = self._path(run, journey, device, runner, strings)
            if found.steps is None:
                journey.status = NEEDS_SIGN_IN if found.needs_sign_in else NOT_REACHED
                journey.detail = f"on base: {found.why}"
                continue
            journey.steps = [s.to_dict() for s in found.steps]
            journey.how = journey.how or found.how
            video, taken, failed = self._take(device, runner, run.app, found.steps,
                                              folder / _slug(journey.name) / "before-raw.mp4",
                                              boot)
            journey.files["before_raw"] = str(video)
            shots[journey.name] = taken
            if failed:
                journey.status, journey.detail = NOT_REACHED, f"on base, {failed}"
            elif self.noise:
                _, again, _ = self._take(device, runner, run.app, found.steps,
                                         folder / _slug(journey.name) / "base2-raw.mp4",
                                         boot, record=False)
                noise[journey.name] = again
        device.uninstall(run.app)
        device.install(head_apk)
        for journey in todo:
            if journey.status == NOT_REACHED and journey.detail.startswith("on base:"):
                found = self._path(run, journey, device, runner, strings)
                if found.steps is None:
                    continue
                journey.steps = [s.to_dict() for s in found.steps]
                journey.how = found.how
                journey.status, journey.detail = NEW, "not reached on the base build"
            elif journey.status != NOT_COMPARED:
                continue
            steps = [Step.from_dict(s) for s in journey.steps]
            video, taken, failed = self._take(device, runner, run.app, steps,
                                              folder / _slug(journey.name) / "after-raw.mp4",
                                              boot)
            journey.files["after_raw"] = str(video)
            before = shots.get(journey.name, [])
            if journey.status == NEW:
                continue
            if failed:
                journey.status = CHANGED
                journey.detail = f"a step that worked on base failed on head: {failed}"
                continue
            self._compare(journey, before, taken, STATUS_BAR.get(run.platform, 0.0),
                          noise.get(journey.name), folder / _slug(journey.name))

    def _path(self, run: Run, journey: Journey, device: "Device", runner: Runner,
              strings: dict[str, str]) -> Found:
        if journey.how == "launch":
            return Found([], "launch")

        def start() -> None:
            device.fresh(run.app)
            device.launch(run.app)

        saved = self.ws.saved_paths().get(run.app, {}).get(journey.name)
        if saved is not None:
            steps = [Step.from_dict(s) for s in saved]
            try:
                start()
                for step in steps:
                    runner.run(step)
                self.log(f"{journey.name}: saved path")
                return Found(steps, "saved")
            except DeviceError as err:
                self.log(f"{journey.name}: saved path failed ({err})")
        if run.platform == "ios":
            return Found(None, "", "finding a path on iOS needs taps, which wait for "
                         "journey-walker's iOS driver; save one with `thennow path`")
        exts = (".kt",) if run.platform == "android" else (".swift",)
        files = [journey.file] if journey.file else []
        goal = Goal(journey.name, journey.kind, journey.file,
                    texts(self.code, files + related_files(self.code, journey.name, exts),
                          strings), journey.chain)
        self.log(f"{journey.name}: exploring")
        found = Explorer(self.llm, runner, self.budget).find(goal, start)
        if found.steps is not None:
            self.ws.save_path(run.app, journey.name, [s.to_dict() for s in found.steps])
            self.log(f"{journey.name}: reached in {len(found.steps)} steps, path saved")
        else:
            self.log(f"{journey.name}: not reached ({found.why})")
        return found

    @staticmethod
    def _take(device: "Device", runner: Runner, app: str, steps: list[Step],
              dest: Path, boot: float = 0.0, record: bool = True
              ) -> tuple[Path | None, list[tuple[bytes, bool]], str]:
        """Record one journey: launch from fresh, every step, a screenshot after each, and
        whether the screen had stopped moving when it was taken. `boot`: seconds a slow
        starting app may stay on its launch screen. `record`: False takes the screenshots
        only."""
        device.fresh(app)
        if record:
            device.start_recording()
        failed = ""
        shots: list[tuple[bytes, bool]] = []
        try:
            device.launch(app)
            # the first screen that holds still is the launch screen of a slow app
            first = runner.settle() if boot else b""
            # the first screen often loads its data over the network: give it longer
            shots.append((runner.settle(first, boot or LAUNCH_EXTRA), runner.settled))
            for n, step in enumerate(steps, 1):
                try:
                    runner.run(step)
                except DeviceError as err:
                    failed = f"step {n} ({step.says()}): {err}"
                    break
                shots.append((runner.settle(), runner.settled))
        finally:
            video = device.stop_recording(dest) if record else None
        dest.parent.mkdir(parents=True, exist_ok=True)
        for n, (png, _) in enumerate(shots):
            dest.with_name(f"{dest.stem.split('-')[0]}-{n}.png").write_bytes(png)
        return video, shots, failed

    @staticmethod
    def _compare(journey: Journey, before: list[tuple[bytes, bool]],
                 after: list[tuple[bytes, bool]], skip_top: float = 0.0,
                 noise: list[tuple[bytes, bool]] | None = None,
                 here: Path | None = None) -> None:
        """Compare the screenshots step by step, as boxes around what differs. A step whose
        screen never stopped moving on either build (an animation that loops) is left out:
        pixels cannot judge it. With `noise`, a second recording of base, the blocks that
        differ between the two base recordings are left out; a step where most of the
        screen changes by itself is left out too. `here`: where to draw the boxes."""
        if not before or len(before) != len(after):
            journey.status = NOT_COMPARED
            journey.detail = "the two runs took different numbers of screenshots"
            return
        pairs = list(zip(before, after, strict=True))
        journey.moving = [n for n, ((_, sa), (_, sb)) in enumerate(pairs) if not (sa and sb)]
        try:
            for n, ((a, _), (b, _)) in enumerate(pairs):
                if n in journey.moving or a == b:
                    continue
                g = regions.grid(a, b)
                ignore: set[int] = set()
                if noise is not None and n < len(noise) and noise[n][0] != a:
                    ignore = regions.mask(regions.grid(a, noise[n][0]))
                    journey.masked[str(n)] = round(regions.share(ignore, g), 3)
                    if regions.share(ignore, g) > regions.NOISY:
                        journey.noisy.append(n)
                        continue
                found = regions.boxes(g, skip_top, ignore)
                if found:
                    journey.differ.append(n)
                    journey.boxes[str(n)] = [list(box) for box in found]
                    if here is not None:
                        here.mkdir(parents=True, exist_ok=True)
                        drawn = regions.draw(b, found, here / f"changes-{n}.png")
                        journey.files["changes"] = str(drawn)
        except (ValueError, SetupError) as err:
            journey.status, journey.detail = NOT_COMPARED, str(err)
            return
        journey.shots = len(pairs)
        last = len(pairs) - 1
        if journey.differ:
            journey.status = CHANGED
        elif last in journey.moving:
            journey.status = NOT_COMPARED
            journey.detail = "the screen kept moving, so its pictures cannot be compared"
        elif last in journey.noisy:
            journey.status = NOT_COMPARED
            journey.detail = ("most of the screen changes by itself between two recordings "
                              "of the same build, so its pictures cannot be compared")
        else:
            journey.status = SAME

    @staticmethod
    def _stitch(journey: Journey, folder: Path) -> None:
        raw_b, raw_a = journey.files.get("before_raw"), journey.files.get("after_raw")
        here = folder / _slug(journey.name)
        if raw_a:
            journey.files["after"] = str(media.normalise(Path(raw_a), here / "after.mp4"))
        if raw_b:
            journey.files["before"] = str(media.normalise(Path(raw_b), here / "before.mp4"))
        if raw_a and raw_b:
            media.side_by_side(here / "before.mp4", here / "after.mp4",
                               here / "side-by-side.mp4", here / "side-by-side.gif")
            journey.files["side"] = str(here / "side-by-side.mp4")
            journey.files["gif"] = str(here / "side-by-side.gif")
        for key in ("before_raw", "after_raw"):
            raw = journey.files.pop(key, None)
            if raw:
                Path(raw).unlink(missing_ok=True)

    @staticmethod
    def _save(run: Run, folder: Path) -> None:
        (folder / "report.json").write_text(json.dumps(run.to_dict(), indent=2) + "\n",
                                            encoding="utf-8")


Device = Emulator | Simulator


def _why(pick: Pick) -> str:
    if pick.relation == "direct":
        return "its own code changed"
    via = pick.chain[0] if pick.chain else "shared code"
    return f"uses {via}, which changed ({pick.hops} step{'s' if pick.hops != 1 else ''} away)"


def _slug(name: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in name).strip("-").lower() or "journey"


def remove_media(folder: Path) -> None:
    """After a confirmed upload: drop the videos and screenshots, keep report.json."""
    for child in folder.iterdir():
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
        elif child.name != "report.json":
            child.unlink(missing_ok=True)

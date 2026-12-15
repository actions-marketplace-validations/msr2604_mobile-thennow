"""One whole run: find the screens, build both versions, record each journey on both,
compare, stitch, then hand the result to a publisher (section 2).

Code decides what to record; replays do the driving; the model only finds a path that no
earlier run saved (section 12). Everything the run learns goes into one JSON report, and the
PR comment and the local HTML page are rendered from it.
"""

import hashlib
import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable, Sequence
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
from thennow.reach import (
    MAX_CALLS,
    MAX_STEPS,
    MIN_STEPS,
    Explorer,
    Found,
    Goal,
    Runner,
    Step,
    related_files,
    string_table,
    texts,
)
from thennow.report import Pick, PrClass, Report
from thennow.workspace import STALE_RUNS, Workspace

SCHEMA = 1
STATUS_BAR = {"android": 0.035, "ios": 0.065}   # its share of the screen's height
REACT_NATIVE = "react-native"
FLUTTER = "flutter"
LAUNCH_EXTRA = 10.0       # more seconds the first screen may take to stop moving
FLUTTER_BOOT = 20.0       # seconds a Flutter debug app may take to draw its first frame
MODEL = os.environ.get("THENNOW_MODEL", "claude-sonnet-5-5")
_LATER = {"sign_in": "needs sign-in", "internal": "developer screen",
          "safety": "behind a step a test never takes"}

Shots = list[tuple[bytes, bool]]   # a recording's screenshots, and whether each settled

# journey statuses
CHANGED, SAME, NOT_COMPARED = "changed", "no visible change", "not compared"
NEEDS_SIGN_IN, NOT_REACHED, NEW = "needs sign-in", "could not reach", "new on head"
UNEXPECTED = "unexpected change"          # a control screen changed
CONTROL = "control"                       # a journey's kind: a screen the PR should not touch
CONTROLS = 2                              # control screens per run, by default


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
    openers: list[str] = field(default_factory=list)   # screens whose code opens it
    on_the_way: list[int] = field(default_factory=list)   # control: earlier steps that differ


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
    local: bool = False          # head is the checkout with uncommitted work (thennow verify)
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
    recordings (a clock, a live feed) is left out of the comparison. `controls`: how many
    screens the finder says the PR does not touch are replayed too, as an alarm for
    changes the finder did not expect (only screens with a saved path, so no model calls)."""

    def __init__(self, home: Path, repo: Path, log: Callable[[str], None] = print,
                 llm: LLM | None = None, avd: str = "", setup: str = "",
                 noise: bool = True, controls: int = CONTROLS,
                 build_args: Sequence[str] = ()) -> None:
        self.home = home
        self.ws = Workspace(home, repo)
        self.log = log
        self._llm = llm
        self.avd = avd
        self.setup = setup
        self.noise = noise                    # record base twice to find what moves alone
        self.controls = controls              # screens the PR should not touch, to replay
        self.build_args = list(build_args)    # more arguments for the build tool
        # a build made with other arguments is another build: cache it apart
        digest = hashlib.sha256("\0".join(self.build_args).encode()).hexdigest()
        self.build_tag = f"-{digest[:8]}" if self.build_args else ""
        self.budget = [MAX_CALLS]             # model calls left in this run
        self.broken: set[str] = set()         # screens whose saved path failed in this run
        self.code = self.ws.src               # the app's folder in the copy (subdir)

    @property
    def llm(self) -> LLM:
        if self._llm is None:
            self._llm = ClaudeCodeLLM(MODEL, "low")
        return self._llm

    def record(self, base: str, head: str, platform: str = "", framework: str = "",
               subdir: str = "", pr: int | None = None, title: str = "") -> tuple[Run, Path]:
        with self.ws.lock():
            return self._record(base, head, platform, framework, subdir, pr, title)

    def _record(self, base: str, head: str, platform: str, framework: str, subdir: str,
                pr: int | None, title: str) -> tuple[Run, Path]:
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
        run.journeys += self._controls(report, run)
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
        run.model_calls = MAX_CALLS - self.budget[0]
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
            journeys.append(Journey(pick.name, pick.kind, why, pick.chain, pick.file,
                                    openers=pick.openers))
        if not journeys and report.pr_class in (PrClass.SHELL, PrClass.NO_SOURCE):
            why = ("the change is in the app shell" if report.pr_class is PrClass.SHELL
                   else "a dependency or resource changed")
            journeys.append(Journey("App start", "screen", why, how="launch"))
        run.notes += report.hints + report.notes
        return journeys

    def _controls(self, report: Report, run: Run) -> list[Journey]:
        """Screens to replay that the PR should not change: saved paths of screens the
        finder did not name, shortest first. None when the change is in the shell or a
        dependency, where every screen may change."""
        if self.controls <= 0 or report.pr_class in (PrClass.SHELL, PrClass.NO_SOURCE):
            return []
        named = {p.name for p in report.picks + report.others} | {j.name for j in run.journeys}
        saved = self.ws.saved_paths().get(run.app, {})
        shaky = self.ws.stale().get(run.app, {})     # replays that failed lately
        free = sorted((name in shaky, len(steps), name) for name, steps in saved.items()
                      if name not in named)
        why = "the finder says this change does not reach it"
        chosen = [Journey(name, CONTROL, why, how="saved") for _, _, name in free[:self.controls]]
        if chosen:
            self.log(f"controls: {', '.join(j.name for j in chosen)}")
        return chosen

    def prepare(self, base: str, platform: str = "", framework: str = "",
                subdir: str = "") -> Path:
        """Build `base` ahead of time (watch mode), so the next run of a change on top of it
        finds the build in the cache and builds only the change."""
        with self.ws.lock(wait=False):
            return self._prepare(base, platform, framework, subdir)

    def _prepare(self, base: str, platform: str, framework: str, subdir: str) -> Path:
        report = finder.find_in_repo(self.ws.repo, base, base, platform, framework, subdir)
        run = Run(run_id(report.base), str(self.ws.repo), report.base, report.base,
                  report.platform, report.framework)
        folder = self.home / "runs" / f"prepare-{run.id}"
        folder.mkdir(parents=True, exist_ok=True)
        self.code = self.ws.src / subdir if subdir else self.ws.src
        if report.platform == "ios":
            return self._build_ios(run, report.framework, subdir, folder, ("base",))[0]
        sdk = sdk_root()
        if sdk is None:
            raise SetupError("the Android SDK was not found: set ANDROID_HOME")
        return self._build(run, report, subdir, sdk, folder, ("base",))[0]

    # ---- builds ------------------------------------------------------------------------
    def _build(self, run: Run, report: Report, subdir: str, sdk: Path,
               folder: Path, sides: tuple[str, ...] = ("base", "head")) -> list[Path]:
        out = []
        for side in sides:
            commit = run.base if side == "base" else run.head
            src = self._checkout(commit, subdir, report.framework)
            app = src / subdir if subdir else src
            if report.framework == FLUTTER:
                name = "flutter-profile"
            else:
                root = rn.android_root(app) if report.framework == REACT_NATIVE else app
                name = gradle.variant(root, gradle.app_module(root))
            slot = name + self.build_tag
            cached = self.ws.cached(commit, slot)
            if cached is not None:
                apk, meta = cached
                self.log(f"{side}: cached build of {commit[:10]}")
                run.seconds[f"build_{side}"] = 0.0
            else:
                log = folder / f"build-{side}.log"
                if report.framework == FLUTTER:
                    self.log(f"{side}: building the Flutter app (profile) at {commit[:10]}")
                    built = flutter.build(app, sdk, log, self.build_args)
                else:
                    if report.framework == REACT_NATIVE:
                        self.log(f"{side}: installing packages and bundling the JavaScript")
                        run.seconds[f"js_{side}"] = rn.prepare(app, folder / f"js-{side}.log")
                    self.log(f"{side}: building {name} at {commit[:10]}")
                    built = gradle.build(root, gradle.app_module(root), name, sdk, log,
                                         self.build_args)
                meta = {"package": built.package, "variant": built.variant}
                apk = self.ws.keep(commit, slot, built.path, meta)
                run.seconds[f"build_{side}"] = built.seconds
            run.app, run.variant = meta["package"], meta["variant"]
            out.append(apk)
        return out

    def _build_ios(self, run: Run, framework: str, subdir: str,
                   folder: Path, sides: tuple[str, ...] = ("base", "head")) -> list[Path]:
        out = []
        for side in sides:
            commit = run.base if side == "base" else run.head
            cached = self.ws.cached(commit, "sim-debug" + self.build_tag, ".app")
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
                    built = flutter.build_ios(root, log, self.build_args)
                else:
                    xroot = rn.ios_root(root) if framework == REACT_NATIVE else root
                    built = xcode.build(xroot, self.ws.work / "derived", log,
                                        extra=self.build_args)
                meta = {"package": built.bundle_id, "variant": f"{built.scheme} Debug"}
                app = self.ws.keep(commit, "sim-debug" + self.build_tag, built.path, meta)
                if framework == REACT_NATIVE:
                    # into the kept copy: a bundle left in Xcode's own output would be
                    # seen by the next build's scripts (a source map upload, say)
                    seconds += rn.bundle_ios(root, app, js)
                run.seconds[f"build_{side}"] = round(built.seconds + seconds, 1)
            run.app, run.variant = meta["package"], meta["variant"]
            out.append(app)
        return out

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
        after: dict[str, list[tuple[bytes, bool]]] = {}
        device.uninstall(run.app)
        device.install(base_apk)
        runner = Runner(device.phone, opener=lambda url: device.open_url(url, run.app))
        self.broken = set()
        todo = openers_first(todo)
        for n, journey in enumerate(todo):
            found = self._path(run, journey, device, runner, strings, folder, "base",
                               self._share(run, todo[n:]))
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
        device.uninstall(run.app)
        device.install(head_apk)
        again = [j for j in todo if j.status == NOT_REACHED and j.kind != CONTROL
                 and j.detail.startswith("on base:")]
        for journey in todo:
            if journey in again:
                found = self._path(run, journey, device, runner, strings, folder, "head",
                                   self._share(run, again[again.index(journey):]))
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
            if journey.status == NEW:
                continue
            if failed and journey.kind == CONTROL:
                # the way to it goes through other screens, which the change may touch;
                # a control is judged on its own screen only, which head did not get to
                journey.status = NOT_COMPARED
                journey.detail = f"head did not get to it: {failed}"
                continue
            if failed:
                journey.status = CHANGED
                journey.detail = f"a step that worked on base failed on head: {failed}"
                continue
            after[journey.name] = taken
        self._finish(run, device, runner, (base_apk, head_apk), folder, todo, boot, shots,
                     after)

    def _finish(self, run: Run, device: "Device", runner: Runner, apks: tuple[Path, Path],
                folder: Path, todo: list[Journey], boot: float,
                shots: dict[str, list[tuple[bytes, bool]]],
                after: dict[str, list[tuple[bytes, bool]]]) -> None:
        """Compare base and head. With the noise check, base is recorded once more, after
        head: what changes by itself during the run (a live feed, a date that rolls over)
        then differs between the two base recordings too, and is left out."""
        noise: dict[str, Shots] = {}
        if self.noise and after:
            device.uninstall(run.app)
            device.install(apks[0])
            for journey in todo:
                if journey.name in after:
                    steps = [Step.from_dict(s) for s in journey.steps]
                    _, again, _ = self._take(device, runner, run.app, steps,
                                             folder / _slug(journey.name) / "base2-raw.mp4",
                                             boot, record=False)
                    noise[journey.name] = again
        top = STATUS_BAR.get(run.platform, 0.0)
        pairs: dict[str, list[tuple[Shots, Shots]]] = {
            name: [(shots.get(name, []), again)] for name, again in noise.items()}
        for journey in todo:
            if journey.name in after:
                self._compare(journey, shots.get(journey.name, []), after[journey.name], top,
                              pairs.get(journey.name), folder / _slug(journey.name),
                              own_only=journey.kind == CONTROL)
        # a change must show again: base and head once more each, for the steps that differ;
        # what differs between recordings of the same build (an engine's pick, an ad) is left out
        suspects = [j for j in todo if j.name in after and j.differ]
        if self.noise and suspects:
            more = self._again(run, device, runner, folder, suspects, boot, apks[1])
            for journey in suspects:
                name = journey.name
                base3, head2 = more[name]
                pairs[name] = [*pairs.get(name, []), (shots[name], base3), (after[name], head2)]
                _clear(journey)
                self._compare(journey, shots[name], after[name], top, pairs[name],
                              folder / _slug(name), own_only=journey.kind == CONTROL)
        for journey in todo:
            if journey.kind == CONTROL and journey.status == CHANGED:
                journey.status = UNEXPECTED

    def _again(self, run: Run, device: "Device", runner: Runner, folder: Path,
               journeys: list[Journey], boot: float,
               head_apk: Path) -> dict[str, tuple[Shots, Shots]]:
        """Record each journey once more on base (still installed) and on head, without
        video. A recording whose steps fail gives no pictures."""
        got: dict[str, list[Shots]] = {j.name: [] for j in journeys}
        for tag in ("base3", "head2"):
            if tag == "head2":
                device.uninstall(run.app)
                device.install(head_apk)
            for journey in journeys:
                steps = [Step.from_dict(s) for s in journey.steps]
                _, taken, failed = self._take(device, runner, run.app, steps,
                                              folder / _slug(journey.name) / f"{tag}-raw.mp4",
                                              boot, record=False)
                got[journey.name].append([] if failed else taken)
        return {name: (two[0], two[1]) for name, two in got.items()}

    def _share(self, run: Run, left: list[Journey]) -> int:
        """Explorer moves for the next screen: the budget split over the screens still to
        look for, so the first hard one cannot use it all."""
        saved = self.ws.saved_paths().get(run.app, {})
        shaky = self.ws.stale().get(run.app, {})
        # a saved path that failed (in this run or lately) will likely need a search too
        searches = sum(1 for j in left if j.how != "launch" and (
            j.name not in saved or j.name in self.broken or j.name in shaky)) or 1
        return max(MIN_STEPS, min(MAX_STEPS, self.budget[0] // searches))

    def _path(self, run: Run, journey: Journey, device: "Device", runner: Runner,
              strings: dict[str, str], folder: Path | None = None, side: str = "",
              moves: int = MAX_STEPS) -> Found:
        if journey.how == "launch":
            return Found([], "launch")

        def launch() -> None:
            device.fresh(run.app)
            device.launch(run.app)

        known = self.ws.saved_paths().get(run.app, {})
        if journey.name in known:
            steps = [Step.from_dict(s) for s in known[journey.name]]
            failed = self._replay(run, journey.name, steps, launch, runner)
            if not failed:
                self.log(f"{journey.name}: saved path")
                return Found(steps, "saved")
            self.log(f"{journey.name}: saved path failed ({failed})")
        why = self.ws.needs_sign_in().get(run.app, {}).get(journey.name)
        if why is not None:
            self.log(f"{journey.name}: needs sign-in (found earlier)")
            return Found(None, "remembered", f"{why} (found in an earlier run)",
                         needs_sign_in=True)
        if run.platform == "ios":
            return Found(None, "", "finding a path on iOS needs taps, which wait for "
                         "journey-walker's iOS driver; save one with `thennow path`")
        exts = (".kt",) if run.platform == "android" else (".swift",)
        files = [journey.file] if journey.file else []
        goal = Goal(journey.name, journey.kind, journey.file,
                    texts(self.code, files + related_files(self.code, journey.name, exts),
                          strings), journey.chain, journey.openers)
        # start on the nearest screen that opens it whose saved path still works
        lead: list[Step] = []

        def start() -> None:
            nonlocal lead
            lead, goal.start = [], ""
            paths = self.ws.saved_paths().get(run.app, {})   # one found just now counts
            near = sorted((len(paths[o]), o) for o in journey.openers
                          if o in paths and o not in self.broken)
            for _, opener in near:
                way = [Step.from_dict(s) for s in paths[opener]]
                failed = self._replay(run, opener, way, launch, runner)
                if not failed:
                    lead, goal.start = way, opener
                    return
                self.log(f"{journey.name}: could not start on {opener} ({failed})")
            launch()

        if self.budget[0] <= 0:      # nothing to search with: skip the launches too
            self.log(f"{journey.name}: not reached (the run's model budget is used up)")
            return Found(None, "explorer", "the run's model budget is used up")
        usable = [o for o in journey.openers if o in known and o not in self.broken]
        self.log(f"{journey.name}: exploring"
                 + (f", may start on {', '.join(usable)}" if usable else "")
                 + f", up to {moves} moves")
        found = Explorer(self.llm, runner, self.budget).find(goal, start, moves)
        if found.steps is not None:
            found.steps = lead + found.steps
        if folder is not None:
            log = folder / _slug(journey.name) / f"explore-{side or 'run'}.json"
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(json.dumps({"screen": journey.name, "started_on": goal.start,
                                       "openers": journey.openers, "moves_allowed": moves,
                                       "reached": found.steps is not None, "why": found.why,
                                       "tried": found.tried}, indent=1))
        if found.steps is not None:
            self.ws.save_path(run.app, journey.name, [s.to_dict() for s in found.steps])
            self.broken.discard(journey.name)
            self.log(f"{journey.name}: reached in {len(found.steps)} steps, path saved")
        else:
            self.log(f"{journey.name}: not reached ({found.why})")
            if found.needs_sign_in:
                self.ws.note_sign_in(run.app, journey.name, found.why)
        return found

    def _replay(self, run: Run, screen: str, steps: list[Step], launch: Callable[[], None],
                runner: Runner) -> str:
        """Replay a saved path from a fresh launch; what failed, or "" when it worked. A
        path that fails is not used again in this run (as a start for another search, or
        counted on in the budget), and the failure counts toward forgetting it."""
        launch()
        try:
            for step in steps:
                runner.run(step)
        except DeviceError as err:
            if screen not in self.broken:
                self.broken.add(screen)
                if self.ws.path_failed(run.app, screen) >= STALE_RUNS:
                    self.log(f"{screen}: saved path forgotten (it failed in {STALE_RUNS} runs)")
            return str(err)
        self.broken.discard(screen)
        self.ws.path_worked(run.app, screen)
        return ""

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
                 noise: list[tuple[Shots, Shots]] | None = None,
                 here: Path | None = None, own_only: bool = False) -> None:
        """Compare the screenshots step by step, as boxes around what differs. A step whose
        screen never stopped moving on either build (an animation that loops) is left out:
        pixels cannot judge it. `noise`: pairs of recordings of the same build; the blocks
        that differ within any pair are left out, and a step where most of the screen
        changes by itself is left out too. `here`: where to draw the boxes. `own_only`: judge
        the last screenshot only, the screen the journey goes to; the ones before it show
        the screens on the way (often the launch screen), which the change may touch. A
        control screen is judged this way: what differs on the way is kept, not judged."""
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
                for one, two in noise or []:
                    if n < min(len(one), len(two)) and one[n][0] != two[n][0]:
                        ignore |= regions.mask(regions.grid(one[n][0], two[n][0]))
                if ignore:
                    journey.masked[str(n)] = round(regions.share(ignore, g), 3)
                    if regions.share(ignore, g) > regions.NOISY:
                        journey.noisy.append(n)
                        continue
                found = regions.boxes(g, skip_top, ignore)
                if found:
                    journey.differ.append(n)
                    journey.boxes[str(n)] = [list(box) for box in found]
                    if here is not None and not (own_only and n < len(pairs) - 1):
                        here.mkdir(parents=True, exist_ok=True)
                        drawn = regions.draw(b, found, here / f"changes-{n}.png")
                        journey.files["changes"] = str(drawn)
        except (ValueError, SetupError) as err:
            journey.status, journey.detail = NOT_COMPARED, str(err)
            return
        journey.shots = len(pairs)
        last = len(pairs) - 1
        if own_only:
            journey.on_the_way = [n for n in journey.differ if n < last]
            journey.differ = [n for n in journey.differ if n == last]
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
            if journey.on_the_way:
                steps = ", ".join(str(n) for n in journey.on_the_way)
                journey.detail = (f"screens on the way to it differ (step {steps}); "
                                  "only the screen itself is judged")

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


def openers_first(journeys: list[Journey]) -> list[Journey]:
    """The screen that opens the most of the others goes first: once it is reached, they
    start from it. Counting, not just "opens one", also orders screens that open each
    other (a hub and its tabs): the hub, which opens all of them, is searched first."""
    opens = {j.name: sum(1 for o in journeys if o is not j and j.name in o.openers)
             for j in journeys}
    return sorted(journeys, key=lambda j: -opens[j.name])


def _clear(journey: Journey) -> None:
    """Forget a comparison, to make it again."""
    journey.differ, journey.moving, journey.noisy, journey.on_the_way = [], [], [], []
    journey.boxes, journey.masked = {}, {}
    journey.files.pop("changes", None)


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


# ---- what a run showed, in one word (for `thennow verify`) -----------------------------
NO_SCREEN = "no screen affected"
UNVERIFIED = "could not verify"


def outcome(run: Run) -> str:
    """Fail closed: "no visible change" only when a screen the change reaches was compared,
    and a control that changed outranks everything."""
    if any(j.status == UNEXPECTED for j in run.journeys):
        return UNEXPECTED
    picks = [j for j in run.journeys if j.kind != CONTROL]
    if not picks:
        return UNVERIFIED if run.skipped else NO_SCREEN     # picks past the cap: not none
    if any(j.status in (CHANGED, NEW) for j in picks):
        return CHANGED
    if any(j.status == SAME for j in picks):
        return SAME
    return UNVERIFIED

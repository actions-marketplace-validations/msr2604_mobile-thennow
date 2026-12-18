"""One iOS simulator for one run, through `xcrun simctl`.

thennow uses its own simulator, named "thennow", made once from the newest iPhone and iOS
the machine has, so it never shares a device with another tool. It holds the same per-device
lock as journey-walker (~/.journey/devices/<udid>.lock). Booted with simctl only, the
simulator has no window: it is headless.

simctl can install, open, look and record, but has no tap: only a UI test may touch an app.
journey-walker's `IOSDevice` is that: a small UI test that runs beside the app and does what
it is told, built once with Xcode into ~/.cache/journey-walker. No real iPhone is needed.
"""

import contextlib
import fcntl
import json
import plistlib
import re
import shutil
import signal
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any

from journey_core.errors import ConfigError, DeviceError
from journey_walker.device.ios import IOSDevice
from mobile_screen_graph import SetupError

NAME = "thennow"
BOOT_SECONDS = 240
DRIVER_AFTER_BOOT = 30.0     # seconds from boot until the driver's runner can start
CLAIMS = Path.home() / ".journey" / "devices"
_PHONE = re.compile(r"^iPhone \d+( Pro)?$")


def simctl(*args: str, timeout: float = 120, data: bytes | None = None) -> bytes:
    try:
        done = subprocess.run(["xcrun", "simctl", *args], capture_output=True, input=data,
                              timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        raise DeviceError(f"simctl {' '.join(args)[:60]}: no answer in {timeout:g} s") from None
    except OSError:
        raise SetupError("xcrun was not found: install Xcode") from None
    if done.returncode:
        raise DeviceError(f"simctl {' '.join(args)[:60]}: "
                          f"{done.stderr.decode(errors='ignore').strip()[:200]}")
    return done.stdout


def devices() -> list[dict[str, Any]]:
    listed = json.loads(simctl("list", "devices", "available", "-j"))
    return [{**d, "runtime": rt} for rt, ds in listed.get("devices", {}).items() for d in ds]


def newest() -> tuple[str, str]:
    """The newest iOS runtime, and the newest iPhone it supports (a plain or Pro model)."""
    runtimes = [r for r in json.loads(simctl("list", "runtimes", "available", "-j"))["runtimes"]
                if r.get("platform", "iOS") == "iOS" and r.get("isAvailable", True)]
    runtimes.sort(key=lambda r: [int(n) for n in re.findall(r"\d+", r["version"])])
    for runtime in reversed(runtimes):
        phones = [d for d in runtime.get("supportedDeviceTypes", [])
                  if _PHONE.match(d.get("name", ""))]
        phones.sort(key=lambda d: (int(re.findall(r"\d+", d["name"])[0]), "Pro" in d["name"]))
        if phones:
            return str(runtime["identifier"]), str(phones[-1]["identifier"])
    raise SetupError("no iOS simulator runtime with an iPhone is installed: add one in Xcode")


class Simulator:
    status_bar = 0.065

    def __init__(self, name: str = NAME, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.name = name or NAME
        self.udid = ""
        self.started = False
        self._booted_at = 0.0
        self._claim: IO[str] | None = None
        self._apps: dict[str, Path] = {}
        self._driver: IOSDevice | None = None
        self.bundle = ""
        self._recording: subprocess.Popen[bytes] | None = None
        self._video: Path | None = None
        self._sleep = sleep
        self._clock = clock

    # ---- life ----------------------------------------------------------------------
    def start(self) -> None:
        mine = [d for d in devices() if d["name"] == self.name]
        if mine:
            self.udid, state = mine[0]["udid"], mine[0]["state"]
        else:
            runtime, phone = newest()
            self.udid = simctl("create", self.name, phone, runtime).decode().strip()
            state = "Shutdown"
        self._take()
        if state != "Booted":
            simctl("boot", self.udid, timeout=BOOT_SECONDS)
            self.started = True
        simctl("bootstatus", self.udid, "-b", timeout=BOOT_SECONDS)
        self._booted_at = self._clock()

    def _take(self) -> None:
        CLAIMS.mkdir(parents=True, exist_ok=True)
        handle = (CLAIMS / f"{self.udid}.lock").open("w", encoding="utf-8")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            raise SetupError(f"the {self.name} simulator is in use by another run") from None
        self._claim = handle

    def shutdown(self) -> None:
        self.stop_recording_quietly()
        if self._driver is not None:
            with contextlib.suppress(Exception):
                self._driver.close()
            self._driver = None
        if self.started:
            with contextlib.suppress(DeviceError):
                simctl("shutdown", self.udid, timeout=60)
            self.started = False
        if self._claim is not None:
            self._claim.close()
            self._claim = None

    def prepare(self) -> None:
        """A fixed clean status bar and light mode, the same for both builds."""
        deadline = self._clock() + 30         # refused until SpringBoard is up after a boot
        while True:
            try:                          # the time must be ISO 8601; it shows in local time
                simctl("status_bar", self.udid, "override", "--time", "2026-01-01T12:00:00Z",
                       "--batteryState", "charged", "--batteryLevel", "100",
                       "--wifiBars", "3", "--cellularBars", "4")
                break
            except DeviceError:
                if self._clock() > deadline:
                    break                 # the comparison skips the status bar anyway
                self._sleep(2.0)
        with contextlib.suppress(DeviceError):
            simctl("ui", self.udid, "appearance", "light")

    # ---- apps ------------------------------------------------------------------------
    def install(self, app: Path) -> None:
        simctl("install", self.udid, str(app), timeout=300)
        self.bundle = _bundle_id(app)
        self._apps[self.bundle] = app

    def uninstall(self, bundle_id: str) -> None:
        if bundle_id and self.udid:
            with contextlib.suppress(DeviceError):
                simctl("uninstall", self.udid, bundle_id, timeout=120)

    def fresh(self, bundle_id: str) -> None:
        """No data from an earlier journey: iOS has no `pm clear`, so the app is removed
        and installed again."""
        app = self._apps.get(bundle_id)
        if app is None:
            raise DeviceError(f"{bundle_id} was not installed by this run")
        with contextlib.suppress(DeviceError):
            simctl("terminate", self.udid, bundle_id, timeout=30)
        self.uninstall(bundle_id)
        self.install(app)

    def launch(self, bundle_id: str) -> None:
        simctl("launch", self.udid, bundle_id, timeout=120)

    def open_url(self, url: str, bundle_id: str = "") -> None:
        del bundle_id                                   # the system picks the app
        if not re.fullmatch(r"[\w+.-]+://[^\s'\"`$\\]+", url):
            raise DeviceError(f"refusing an odd link: {url!r}")
        simctl("openurl", self.udid, url, timeout=60)

    # ---- looking -------------------------------------------------------------------------
    def screenshot(self) -> bytes:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "shot.png"
            simctl("io", self.udid, "screenshot", "--type=png", str(path), timeout=60)
            return path.read_bytes()

    @property
    def phone(self) -> IOSDevice:
        """journey-walker's driver, started when first asked for."""
        if self._driver is not None:
            return self._driver
        if not self.bundle:
            raise DeviceError("no app is installed yet, so there is nothing to drive")
        if self._claim is not None:            # the driver takes the same lock itself
            self._claim.close()
            self._claim = None
        if self.started:                       # the runner dies on a phone that just booted
            self._sleep(max(0.0, self._booted_at + DRIVER_AFTER_BOOT - self._clock()))
        self._driver = IOSDevice(self.bundle, serial=self.udid)
        try:
            self._driver.claim()
        except (ConfigError, DeviceError) as err:
            raise SetupError(f"the iOS driver did not start: {err}") from err
        return self._driver

    # ---- recording ------------------------------------------------------------------------
    def start_recording(self) -> None:
        self._video = Path(tempfile.mkdtemp(prefix="thennow-")) / "video.mp4"
        self._recording = subprocess.Popen(
            ["xcrun", "simctl", "io", self.udid, "recordVideo", "--codec=h264", "--force",
             str(self._video)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = self._clock() + 15
        while not self._video.exists() and self._clock() < deadline:
            self._sleep(0.2)
        if not self._video.exists():
            self.stop_recording_quietly()
            raise DeviceError("the simulator did not start recording")

    def stop_recording(self, dest: Path) -> Path:
        if self._recording is None or self._video is None:
            raise DeviceError("not recording")
        self._recording.send_signal(signal.SIGINT)
        try:
            self._recording.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self._recording.kill()
        self._recording = None
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._video.replace(dest)
        shutil.rmtree(self._video.parent, ignore_errors=True)   # simctl may leave a temp file
        self._video = None
        return dest

    def stop_recording_quietly(self) -> None:
        if self._recording is not None:
            self._recording.kill()
            self._recording = None
        if self._video is not None:
            self._video.unlink(missing_ok=True)
            with contextlib.suppress(OSError):
                shutil.rmtree(self._video.parent, ignore_errors=True)
            self._video = None


def _bundle_id(app: Path) -> str:
    with (app / "Info.plist").open("rb") as f:
        return str(plistlib.load(f)["CFBundleIdentifier"])

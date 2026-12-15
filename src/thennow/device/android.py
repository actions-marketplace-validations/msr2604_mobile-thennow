"""The Android emulator: start it headless, make both builds start the same way, install,
open, record, shut down.

Reading the screen and touching it come from `journey_walker`'s `AndroidDevice`; this module
adds what a recording run needs on top: the emulator's life, app installs, deep links and
screen recording. Only emulators are driven, never a phone.
"""

import contextlib
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from journey_core.errors import DeviceError
from journey_walker.device.android import AndroidDevice
from journey_walker.device.android.adb import Adb
from mobile_screen_graph import SetupError

BOOT_SECONDS = 240
_REMOTE_VIDEO = "/sdcard/thennow.mp4"
_DEMO = "com.android.systemui.demo"


def sdk_root() -> Path | None:
    """The Android SDK: ANDROID_HOME, ANDROID_SDK_ROOT, or the usual place on a Mac."""
    for name in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if os.environ.get(name):
            return Path(os.environ[name])
    for usual in (Path.home() / "Library" / "Android" / "sdk", Path.home() / "Android" / "Sdk"):
        if usual.is_dir():
            return usual
    return None


def tool(name: str) -> str | None:
    """`adb` or `emulator`, from the SDK first, then from PATH."""
    root = sdk_root()
    sub = {"adb": "platform-tools", "emulator": "emulator"}[name]
    if root is not None and (root / sub / name).exists():
        return str(root / sub / name)
    return shutil.which(name)


def avds() -> list[str]:
    exe = tool("emulator")
    if exe is None:
        return []
    out = subprocess.run([exe, "-list-avds"], capture_output=True, text=True, check=False)
    return [line.strip() for line in out.stdout.splitlines()
            if line.strip() and not line.startswith(("INFO", "WARNING", "ERROR"))]


class Emulator:
    """One emulator for one run. `start()` uses a running emulator of the same AVD, or
    starts one headless; an emulator of another AVD may be another tool's and is left
    alone. `shutdown()` stops only an emulator this object started."""

    status_bar = 0.035

    def __init__(self, avd: str = "", sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic) -> None:
        exe = tool("adb")
        if exe is None:
            raise SetupError("adb was not found: install the Android SDK platform-tools, or "
                             "set ANDROID_HOME")
        self.adb_exe = exe
        self.avd = avd
        self.serial = ""
        self.started = False
        self._process: subprocess.Popen[bytes] | None = None
        self._recording: subprocess.Popen[bytes] | None = None
        self._sleep = sleep
        self._clock = clock
        self._phone: AndroidDevice | None = None

    # ---- life ----------------------------------------------------------------------
    def start(self) -> None:
        if not self.avd:
            names = avds()
            if not names:
                raise SetupError("no emulator image (AVD) was found: create one first")
            self.avd = names[0]
        for serial in self._emulators():
            if self._avd_of(serial) == self.avd:
                self.serial = serial
                break
        else:
            self._launch()
        self._wait_boot()

    def _avd_of(self, serial: str) -> str:
        try:
            out = subprocess.run([self.adb_exe, "-s", serial, "emu", "avd", "name"],
                                 capture_output=True, text=True, timeout=10, check=False)
        except subprocess.TimeoutExpired:
            return ""
        return out.stdout.splitlines()[0].strip() if out.stdout else ""

    def shutdown(self) -> None:
        self.stop_recording_quietly()
        if self._phone is not None:
            self._phone.close()
            self._phone = None
        if not self.started:
            return
        with contextlib.suppress(DeviceError):
            self._adb("emu", "kill", timeout=20)
        if self._process is not None:
            try:
                self._process.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self.started = False

    def _emulators(self) -> list[str]:
        out = subprocess.run([self.adb_exe, "devices"], capture_output=True, text=True,
                             check=False).stdout
        return [line.split()[0] for line in out.splitlines()[1:]
                if line.startswith("emulator-") and line.split()[-1] == "device"]

    def _launch(self) -> None:
        exe = tool("emulator")
        if exe is None:
            raise SetupError("the Android emulator was not found: install it with the SDK "
                             "manager, or set ANDROID_HOME")
        name = self.avd or next(iter(avds()), "")
        if not name:
            raise SetupError("no Android virtual device exists: create one "
                             "(avdmanager create avd, or Android Studio once)")
        before = set(self._emulators())
        self._process = subprocess.Popen(
            [exe, "-avd", name, "-no-window", "-no-audio", "-no-boot-anim",
             "-no-snapshot-save", "-netdelay", "none", "-netspeed", "full"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self.started, self.avd = True, name
        deadline = self._clock() + BOOT_SECONDS
        while self._clock() < deadline:
            if self._process.poll() is not None:
                raise DeviceError(f"the emulator {name} stopped while starting")
            listed = subprocess.run([self.adb_exe, "devices"], capture_output=True,
                                    text=True, check=False).stdout
            new = [line.split()[0] for line in listed.splitlines()[1:]
                   if line.startswith("emulator-") and line.split()[0] not in before]
            if new:
                self.serial = new[0]
                return
            self._sleep(1)
        raise DeviceError(f"the emulator {name} did not appear in {BOOT_SECONDS} s")

    def _wait_boot(self) -> None:
        deadline = self._clock() + BOOT_SECONDS
        while self._clock() < deadline:
            try:
                if self._shell("getprop sys.boot_completed", timeout=10).strip() == "1":
                    return
            except DeviceError:
                pass
            self._sleep(1)
        raise DeviceError(f"{self.serial} did not finish booting in {BOOT_SECONDS} s")

    # ---- the same start for both builds (R16) -------------------------------------------
    def prepare(self) -> None:
        """Animations off, screen awake and unlocked, a fixed clean status bar, no error
        dialogs, and the home screen in front (a cold boot is busy for a while)."""
        self._shell("settings put global hide_error_dialogs 1")
        self._settled()
        for key in ("window_animation_scale", "transition_animation_scale",
                    "animator_duration_scale"):
            self._shell(f"settings put global {key} 0")
        self._shell("svc power stayon true")
        self._shell("input keyevent KEYCODE_WAKEUP")
        self._shell("wm dismiss-keyguard")
        self._shell("settings put global sysui_demo_allowed 1")
        for extras in ("-e command enter", "-e command clock -e hhmm 1200",
                       "-e command battery -e level 100 -e plugged false",
                       "-e command network -e wifi show -e level 4 -e mobile hide",
                       "-e command notifications -e visible false"):
            self._shell(f"am broadcast -a {_DEMO} {extras}")

    def _settled(self, seconds: float = 90.0) -> None:
        """Wait until a home screen is the resumed activity and no "isn't responding"
        dialog is up; tap Wait on one if it is."""
        deadline = self._clock() + seconds
        while self._clock() < deadline:
            self._shell("input keyevent KEYCODE_HOME")
            windows = self._shell("dumpsys window windows | grep -E 'mCurrentFocus|Application "
                                  "Not Responding' || true")
            if "Not Responding" in windows or "aerr" in windows:
                self._shell("input keyevent KEYCODE_ENTER")     # "Wait" has focus
            elif "launcher" in windows.lower() or "home" in windows.lower():
                return
            self._sleep(2.0)

    # ---- apps ---------------------------------------------------------------------
    def install(self, apk: Path) -> None:
        self._adb("install", "-r", "-t", "-g", str(apk), timeout=300)

    def uninstall(self, package: str) -> None:
        with contextlib.suppress(DeviceError):        # not installed
            self._adb("uninstall", package, timeout=60)

    def installed(self, package: str) -> bool:
        return f"package:{package}" in self._shell(f"pm list packages {package}").split()

    def fresh(self, package: str) -> None:
        """Stop the app and wipe its data, so every journey starts from first launch."""
        self._shell(f"am force-stop {package}")
        self._shell(f"pm clear {package}")
        self.grant(package)

    def grant(self, package: str) -> None:
        """Grant every permission the app asks for. `pm clear` takes back what `install -g`
        gave, and a system prompt would cover the first screen of both builds."""
        dump = self._shell(f"dumpsys package {package}")
        wanted, inside = [], False
        for line in dump.splitlines():
            text = line.strip()
            if text.startswith("requested permissions:"):
                inside = True
                continue
            if inside:
                if not text.startswith("android.permission.") and ":" in text:
                    break
                name = text.split(":")[0].strip()
                if re.fullmatch(r"[\w.]+", name):
                    wanted.append(name)
        for name in dict.fromkeys(wanted):
            with contextlib.suppress(DeviceError):       # normal permissions refuse a grant
                self._shell(f"pm grant {package} {name} 2>/dev/null || true")

    def launch(self, package: str) -> None:
        """Start the app as the home screen does: its launcher activity, with the MAIN
        action and LAUNCHER category (some apps act on a bare start differently)."""
        main = "-a android.intent.action.MAIN -c android.intent.category.LAUNCHER"
        component = launcher(package, self._shell(
            f"cmd package query-activities --brief {main} {package}"))
        if not component:
            raise DeviceError(f"{package} has no launcher activity")
        self._shell(f"am start -W {main} -n {component}", timeout=60)

    def open_url(self, url: str, package: str) -> None:
        if not re.fullmatch(r"[\w+.-]+://[^\s'\"`$\\]+", url):
            raise DeviceError(f"refusing an odd link: {url!r}")
        self._shell(f"am start -W -a android.intent.action.VIEW -d '{url}' {package}",
                    timeout=60)

    # ---- looking and touching -------------------------------------------------------
    @property
    def phone(self) -> AndroidDevice:
        if self._phone is None:
            self._phone = AndroidDevice(Adb(self.serial, self.adb_exe), self.serial)
            self._phone.claim()
        return self._phone

    def screenshot(self) -> bytes:
        png = self._adb_bytes("exec-out", "screencap", "-p")
        if not png.startswith(b"\x89PNG"):
            raise DeviceError("the emulator returned no screenshot")
        return png

    # ---- recording ------------------------------------------------------------------
    def start_recording(self) -> None:
        self._shell(f"rm -f {_REMOTE_VIDEO}")
        self._recording = subprocess.Popen(
            [self.adb_exe, "-s", self.serial, "shell", "screenrecord", "--bit-rate", "4000000",
             _REMOTE_VIDEO], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)
        deadline = self._clock() + 10
        while self._clock() < deadline:           # wait until the file exists: frames flow
            if self._shell(f"ls {_REMOTE_VIDEO} 2>/dev/null || true").strip():
                return
            self._sleep(0.2)
        raise DeviceError("screen recording did not start")

    def stop_recording(self, dest: Path) -> Path:
        if self._recording is None:
            raise DeviceError("no recording is running")
        self._shell("pkill -INT screenrecord || true")
        try:
            self._recording.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self._recording.kill()
        self._recording = None
        last, deadline = -1, self._clock() + 10
        while self._clock() < deadline:           # the file is closed once it stops growing
            size = self._shell(f"stat -c %s {_REMOTE_VIDEO} 2>/dev/null || echo 0").strip()
            if size == str(last) and last > 0:
                break
            last = int(size) if size.isdigit() else 0
            self._sleep(0.3)
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._adb("pull", _REMOTE_VIDEO, str(dest), timeout=120)
        self._shell(f"rm -f {_REMOTE_VIDEO}")
        return dest

    def stop_recording_quietly(self) -> None:
        if self._recording is not None:
            with contextlib.suppress(DeviceError):
                self._shell("pkill -INT screenrecord || true")
            self._recording.kill()
            self._recording = None

    # ---- adb ------------------------------------------------------------------------
    def _adb_bytes(self, *args: str, timeout: float = 60) -> bytes:
        return Adb(self.serial, self.adb_exe).run(*args, timeout=timeout)

    def _adb(self, *args: str, timeout: float = 60) -> str:
        return self._adb_bytes(*args, timeout=timeout).decode(errors="ignore")

    def _shell(self, command: str, timeout: float = 30) -> str:
        return self._adb("shell", command, timeout=timeout)


def launcher(package: str, listing: str) -> str:
    """The app's own launcher activity from `cmd package query-activities --brief`.
    Debug builds often add a second one for a tool (LeakCanary, Chucker), and then
    `resolve-activity` answers with the system chooser; the tool's is skipped."""
    found = [w for w in listing.split() if w.startswith(f"{package}/")]
    own = [c for c in found if not _DEBUG_TOOL.search(c)]
    return (own or found or [""])[0]


_DEBUG_TOOL = re.compile(r"/(?:leakcanary|com\.chuckerteam|com\.facebook\.flipper|"
                         r"com\.readystatesoftware\.chuck)\.", re.I)

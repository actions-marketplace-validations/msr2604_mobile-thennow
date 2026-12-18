"""thennow drives one emulator, which it started itself. A phone on the cable, an emulator
somebody has open and another tool's emulator are never touched.

`adb` and `emulator` are small scripts here that write down every command they get."""

import os
import signal
import socket
import stat
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from journey_core.errors import DeviceError
from mobile_screen_graph import SetupError

from thennow import cli
from thennow.device import android
from thennow.device.android import ROOM, Emulator, choose, free_port, sweep

# what is attached before the run: the user's phone, and an emulator they have open
ADB = """#!/bin/sh
echo "$@" >> "{log}"
if [ "$1" = devices ]; then
  echo "List of devices attached"
  echo "PHONE123\tdevice"
  echo "emulator-5554\tdevice"
  for f in "{up}"/*; do [ -e "$f" ] && echo "emulator-$(basename "$f")\tdevice"; done
  exit 0
fi
if [ "$1" != -s ]; then echo "did this to whatever is attached"; exit 0; fi
port=${{2#emulator-}}
case "$*" in
  "-s emulator-5554 emu avd name") printf 'Mine\\r\\nOK\\r\\n';;
  *"emu avd name") [ -e "{up}/$port" ] && cat "{up}/$port";;
  *"emu kill") rm -f "{up}/$port";;
  *sys.boot_completed*) echo 1;;
esac
exit 0
"""
EMULATOR = """#!/bin/sh
if [ "$1" = -list-avds ]; then printf 'Mine\\nOther\\n'; exit 0; fi
echo "$@" >> "{log}.emulator"
echo "$ANDROID_TMP" > "{log}.room"; echo big > "$ANDROID_TMP/changes.qcow2"
{start}
"""
STARTS = """printf '%s\\r\\nOK\\r\\n' "$2" > "{up}/$4"
while [ -e "{up}/$4" ]; do sleep 0.05; done"""


class Bench:
    def __init__(self, tmp_path: Path) -> None:
        self.sdk, self.log, self.up = tmp_path / "sdk", tmp_path / "log", tmp_path / "up"
        self.up.mkdir()
        self._tool("platform-tools/adb", ADB.format(log=self.log, up=self.up))
        self.emulator(STARTS.format(up=self.up))

    def _tool(self, name: str, text: str) -> None:
        path = self.sdk / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(path.stat().st_mode | stat.S_IEXEC)

    def emulator(self, start: str) -> None:
        self._tool("emulator/emulator", EMULATOR.format(log=self.log, start=start))

    def commands(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []

    def on_others(self) -> list[str]:
        """Commands that reached anything but the run's own emulator. Listing devices and
        asking an emulator for its name change nothing."""
        own = {f"-s emulator-{p}" for p in range(5556, 5684, 2)}
        return [c for c in self.commands() if c != "devices" and not c.endswith("emu avd name")
                and not c.startswith(tuple(own))]


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Bench]:
    made = Bench(tmp_path)
    monkeypatch.setenv("ANDROID_HOME", str(made.sdk))
    monkeypatch.setattr(android, "BOOT_SECONDS", 3)
    monkeypatch.setattr(android, "free_port", lambda: 5580)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))     # its rooms, and only its
    yield made
    for left in made.up.iterdir():
        left.unlink()


def test_a_run_starts_its_own_emulator_and_touches_nothing_else(bench: Bench) -> None:
    device = Emulator()
    device.start()
    assert device.serial == "emulator-5580"
    device.install(Path("a.apk"))
    device.uninstall("pkg")
    process = device._process
    room = Path(Path(f"{bench.log}.room").read_text().strip())
    assert (room / "changes.qcow2").exists()
    device.shutdown()
    assert process is not None
    assert process.poll() is not None                      # it is gone, not left running
    assert not room.exists()                               # and so are its temporary files
    assert bench.on_others() == []
    assert "-s emulator-5580 uninstall pkg" in bench.commands()
    asked = Path(f"{bench.log}.emulator").read_text()
    assert asked.startswith("-avd Other -port 5580 -read-only -no-window")   # Mine is open


@pytest.mark.parametrize("start", ["sleep 30", "exit 1"])
def test_an_emulator_that_never_comes_up_leaves_the_phone_alone(bench: Bench, start: str) -> None:
    bench.emulator(start)
    device = Emulator()
    with pytest.raises(DeviceError):
        device.start()
    process = device._process
    device.uninstall("pkg")                                # what a run does at its end
    with pytest.raises(DeviceError, match="no emulator of this run"):
        device.install(Path("a.apk"))
    device.shutdown()
    assert bench.on_others() == []
    assert process is not None
    assert process.poll() is not None


def test_an_emulator_another_tool_starts_meanwhile_is_not_taken(bench: Bench) -> None:
    (bench.up / "5582").write_text("Other\r\nOK\r\n")     # not ours: ours is 5580
    bench.emulator("sleep 30")
    device = Emulator()
    with pytest.raises(DeviceError, match="did not appear"):
        device.start()
    device.shutdown()
    assert not [c for c in bench.commands() if "5582" in c and "avd name" not in c]


def test_an_emulator_that_ignores_the_kill_is_ended(bench: Bench) -> None:
    bench.emulator(f"trap '' HUP\nprintf 'Other\\r\\nOK\\r\\n' > \"{bench.up}/$4\"\n"
                   "sleep 300 & wait")
    device = Emulator()
    device.start()
    process = device._process
    assert process is not None
    Emulator._end(process, 0.1)
    assert process.poll() is not None
    with pytest.raises(ProcessLookupError):
        os.killpg(process.pid, 0)                          # nor what it had started
    device.shutdown()


@pytest.mark.parametrize(("said", "heard"), [
    ("ERROR | Running multiple emulators with the same AVD is an experimental feature.\n"
     "Please use -read-only flag to enable this feature.", "already open: close it"),
    ("INFO | hello\nFATAL | Not enough disk space to run AVD", "Not enough disk space"),
    ("", "stopped while starting"),
])
def test_why_it_did_not_start_is_said(bench: Bench, said: str, heard: str) -> None:
    (bench.up.parent / "said").write_text(said)
    bench.emulator(f'cat "{bench.up.parent}/said"; exit 1')
    device = Emulator("Other")
    with pytest.raises(DeviceError, match=heard) as err:
        device.start()
    assert "hello" not in str(err.value)
    device.shutdown()


def test_which_emulator_is_started() -> None:
    assert choose(["A", "thennow", "B"], "", set()) == "thennow"
    assert choose(["A", "B"], "", {"A"}) == "B"            # the one nobody has open
    assert choose(["A", "thennow"], "", {"thennow"}) == "A"
    assert choose(["A"], "", {"A"}) == "A"                 # no other: it may still work
    assert choose(["A", "B"], "B", {"B"}) == "B"           # asked for by name
    with pytest.raises(SetupError, match="no emulator named C; there are: A, B"):
        choose(["A", "B"], "C", set())
    with pytest.raises(SetupError, match="thennow setup"):
        choose([], "", set())


def test_a_port_in_use_is_passed_over() -> None:
    first = free_port()
    with socket.socket() as held:
        held.bind(("127.0.0.1", first + 1))                # the second of the pair
        assert free_port() > first
    assert first % 2 == 0


# what Android 17 answers: the window in front is not in `dumpsys window windows` any more
FRONT = "  mCurrentFocus=Window{{93e u0 com.google.android.apps.nexuslauncher/{}}}\n"


def test_the_home_screen_is_seen_at_once(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    waited: list[float] = []
    device = Emulator(sleep=waited.append, clock=lambda: sum(waited))
    asked: list[str] = []

    def shell(command: str, timeout: float = 30) -> str:
        asked.append(command)
        return FRONT.format(".NexusLauncherActivity") if command.startswith(
            "dumpsys window |") else ""

    monkeypatch.setattr(device, "_shell", shell)
    device.prepare()
    assert waited == []
    assert "settings put global animator_duration_scale 0" in asked


# ---- a run that is stopped, or killed --------------------------------------------------------
def _gone() -> int:
    """The id of a process that no longer exists."""
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    done.wait()
    return done.pid


def _stand_in(*args: str) -> "subprocess.Popen[bytes]":
    """A process that looks, to `ps`, like what `args` say it is."""
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", *args],
                            start_new_session=True)


def _room(tmp_path: Path, owner: int, emulator: int) -> Path:
    room = tmp_path / f"{ROOM}{emulator}"
    room.mkdir()
    (room / "owner").write_text(f"{owner} {emulator}\n")
    (room / "changes.qcow2").write_text("big")
    return room


def test_the_emulator_of_a_run_that_was_killed_is_ended_by_the_next_run(tmp_path: Path) -> None:
    left = _stand_in("-avd", "Mine", "-read-only", "-no-window")
    room = _room(tmp_path, _gone(), left.pid)
    try:
        assert sweep(tmp_path) == [left.pid]
        assert left.wait(timeout=10) is not None
        assert not room.exists()                        # its hundreds of MB go too
    finally:
        left.kill()


def test_the_emulator_of_a_run_that_is_still_going_is_left_alone(tmp_path: Path) -> None:
    theirs = _stand_in("-avd", "Mine", "-read-only", "-no-window")
    room = _room(tmp_path, os.getpid(), theirs.pid)
    try:
        assert sweep(tmp_path) == []
        assert theirs.poll() is None
        assert room.exists()
    finally:
        theirs.kill()


def test_a_process_that_only_has_the_old_number_is_not_ended(tmp_path: Path) -> None:
    """The system gives a dead process's id to a new one."""
    other = _stand_in("something", "else")
    _room(tmp_path, _gone(), other.pid)
    try:
        assert sweep(tmp_path) == []
        assert other.poll() is None
    finally:
        other.kill()


def _told_to_stop() -> None:
    os.kill(os.getpid(), signal.SIGTERM)
    signal.pause()


def test_a_run_told_to_stop_unwinds_like_ctrl_c() -> None:
    """A cancelled CI job sends SIGTERM: the run's `finally` blocks shut the emulator down."""
    before = signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGHUP)
    try:
        cli._stop_cleanly()
        with pytest.raises(KeyboardInterrupt):
            _told_to_stop()
    finally:
        signal.signal(signal.SIGTERM, before[0])
        signal.signal(signal.SIGHUP, before[1])


def test_a_stopped_command_says_so_and_exits_130(monkeypatch: pytest.MonkeyPatch,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    def stopped(_args: object) -> int:
        raise KeyboardInterrupt

    before = signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGHUP)
    monkeypatch.setattr(cli, "_command", stopped)
    try:
        assert cli.main(["doctor"]) == 130
    finally:
        signal.signal(signal.SIGTERM, before[0])
        signal.signal(signal.SIGHUP, before[1])
    assert "stopped" in capsys.readouterr().err

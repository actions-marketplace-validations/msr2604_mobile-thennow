"""The Phase 1 pieces that need no device: steps, the explorer, screenshot compare, the
comment, saved paths and the run's plan."""

import json
import plistlib
import shutil
import struct
import zlib
from pathlib import Path

import pytest
from journey_core.errors import ConfigError, DeviceError
from journey_core.screen import Element, Observation
from journey_core.testing import FakeLLM

from thennow import media, publish, regions
from thennow.build import xcode
from thennow.device import ios
from thennow.reach import MAX_STEPS, MIN_STEPS, Explorer, Goal, Runner, Step, matching, texts
from thennow.report import Pick, PrClass, Report
from thennow.run import (
    CHANGED,
    CONTROL,
    NEEDS_SIGN_IN,
    NOT_COMPARED,
    SAME,
    Journey,
    Recorder,
    openers_first,
)
from thennow.workspace import STALE_RUNS, Workspace


class FakePhone:
    """A two-screen app: Home with a "Saved" tab; tapping it shows Saved."""

    def __init__(self) -> None:
        self.screen = "home"
        self.taps: list[tuple[int, int]] = []

    def elements(self) -> tuple[Element, ...]:
        if self.screen == "home":
            return (Element(0, "android.widget.FrameLayout", bounds=(0, 0, 1080, 2400)),
                    Element(1, "android.view.View", text="For you", clickable=True,
                            bounds=(0, 2200, 540, 2400)),
                    Element(2, "android.view.View", desc="Saved", clickable=True,
                            bounds=(540, 2200, 1080, 2400)))
        return (Element(0, "android.widget.TextView", text="No saved updates",
                        bounds=(0, 1000, 1080, 1100)),)

    def observe(self, screenshot: bool = True) -> Observation:
        return Observation(self.screen.encode() if screenshot else b"", self.elements(),
                           "app", (1080, 2400))

    def tap(self, x: int, y: int) -> None:
        self.taps.append((x, y))
        if self.screen == "home" and x > 540 and y > 2200:
            self.screen = "saved"

    def press_back(self) -> None:
        self.screen = "home"

    def swipe(self, x1: int, y1: int, x2: int, y2: int, ms: int = 400) -> None:
        pass


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def runner(phone: FakePhone) -> Runner:
    clock = Clock()
    return Runner(phone, sleep=clock.sleep, clock=clock)


# ---- steps -------------------------------------------------------------------------------
def test_a_step_finds_its_element_by_label_and_taps_its_center() -> None:
    phone = FakePhone()
    runner(phone).run(Step("tap", "Saved"))
    assert phone.taps == [(810, 2300)]
    assert phone.screen == "saved"


def test_a_missing_element_fails_after_the_wait() -> None:
    with pytest.raises(DeviceError, match="not on screen"):
        runner(FakePhone()).run(Step("tap", "Settings"))


def test_labels_match_without_case_and_a_renamed_id_falls_back_to_the_label() -> None:
    els = (Element(0, "V", text="Saved", resource_id="app:id/tab", bounds=(0, 0, 10, 10)),)
    assert matching(els, Step("tap", "saved")) is els[0]
    assert matching(els, Step("tap", "Saved", "other")) is els[0]
    assert matching(els, Step("tap", "Bookmarks", "tab")) is None


def test_a_long_label_saved_cut_short_still_finds_its_element() -> None:
    long = "<i>Rugrats: Search for Reptar</i> Rugrats: Search for Reptar 1998 video game Rugrats"
    els = (Element(0, "V", desc=long, clickable=True, bounds=(0, 0, 10, 10)),)
    obs = Observation(b"", els, "app", (1080, 2400))
    step = Explorer._step("tap", 0, obs)
    assert step is not None
    assert len(step.label) == 80
    assert matching(els, step) is els[0]
    assert matching(els, Step("tap", "<i>Rugrats")) is None     # a short label must be whole


def test_settle_waits_out_a_frozen_spinner() -> None:
    phone = FakePhone()
    looks = iter([True, True, True, False])
    real = phone.elements

    def elements() -> tuple[Element, ...]:
        spin = (Element(9, "android.widget.ProgressBar", bounds=(0, 0, 50, 50)),)
        return real() + (spin if next(looks, False) else ())

    phone.elements = elements  # type: ignore[method-assign]
    clock = Clock()
    runner = Runner(phone, sleep=clock.sleep, clock=clock)
    runner.settle()
    assert runner.settled
    assert clock.now == pytest.approx(1.8)        # last spinner at 0.6, then 1 s still


def test_steps_survive_a_round_trip() -> None:
    step = Step("tap", point=(0.5, 0.25))
    assert Step.from_dict(step.to_dict()) == step


# ---- the explorer ---------------------------------------------------------------------------
def test_the_explorer_taps_what_the_model_picks_and_stops_when_done() -> None:
    phone = FakePhone()
    answers = iter([{"move": "tap", "element": 2, "needs_sign_in": False, "reason": "tab"},
                    {"move": "done", "element": -1, "needs_sign_in": False, "reason": "here"}])
    llm = FakeLLM(lambda _r: next(answers))
    budget = [10]
    found = Explorer(llm, runner(phone), budget).find(Goal("BookmarksNavKey"), lambda: None)
    assert found.steps == [Step("tap", "Saved")]
    assert budget == [8]
    assert found.calls == 2
    assert "Saved" in llm.requests[0].prompt
    assert "BookmarksNavKey" in llm.requests[0].prefix


def test_a_screen_behind_sign_in_is_reported_as_such() -> None:
    llm = FakeLLM(lambda _r: {"move": "give_up", "element": -1, "needs_sign_in": True,
                              "reason": "account page"})
    found = Explorer(llm, runner(FakePhone()), [5]).find(Goal("Profile"), lambda: None)
    assert found.steps is None
    assert found.needs_sign_in


def test_no_model_login_stops_all_asking() -> None:
    llm = FakeLLM(lambda _r: ConfigError("Claude Code is not signed in"))
    budget = [5]
    found = Explorer(llm, runner(FakePhone()), budget).find(Goal("X"), lambda: None)
    assert found.steps is None
    assert "signed in" in found.why
    assert budget == [0]


def test_an_empty_budget_asks_nothing() -> None:
    llm = FakeLLM(lambda _r: {})
    found = Explorer(llm, runner(FakePhone()), [0]).find(Goal("X"), lambda: None)
    assert found.steps is None
    assert not llm.requests


def test_texts_reads_literals_and_string_resources(tmp_path: Path) -> None:
    res = tmp_path / "app/src/main/res/values"
    res.mkdir(parents=True)
    (res / "strings.xml").write_text('<resources><string name="empty">No saved updates'
                                     "</string></resources>")
    (tmp_path / "Screen.kt").write_text('Text(stringResource(R.string.empty))\n'
                                        'Text("Browse topics")\nval key = "screen_key"\n')
    assert texts(tmp_path, ["Screen.kt"]) == ["No saved updates", "Browse topics"]


# ---- screenshots ------------------------------------------------------------------------------
def png(width: int, height: int, pixel: bytes, changed: int = 0) -> bytes:
    rows = b""
    for y in range(height):
        row = bytearray(pixel * width)
        if y < changed:
            row[0:3] = b"\xff\x00\x00"
        rows += b"\x00" + bytes(row)

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body)))

    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows))
            + chunk(b"IEND", b""))


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_screenshots_match_unless_enough_pixels_differ() -> None:
    a = png(100, 100, b"\x10\x20\x30")
    assert media.same(a, png(100, 100, b"\x10\x20\x30"))
    assert media.same(a, png(100, 100, b"\x10\x20\x30", changed=5))     # 5 px: noise
    assert not media.same(a, png(100, 100, b"\x10\x20\x30", changed=60))
    assert not media.same(a, png(100, 50, b"\x10\x20\x30"))


# ---- the comment ------------------------------------------------------------------------------
def test_the_comment_leads_with_changes_and_folds_the_rest() -> None:
    run = {"id": "r1", "base": "a" * 40, "head": "b" * 40, "platform": "android",
           "variant": "demoDebug", "pr_class": "direct", "version": "0.1", "seconds": {},
           "journeys": [
               {"name": "Home", "why": "uses X", "status": "no visible change", "steps": [],
                "detail": "", "files": {}},
               {"name": "Saved", "why": "its own code changed", "status": "changed",
                "differ": [1], "shots": 2, "detail": "",
                "steps": [{"action": "tap", "label": "Saved"}], "files": {}}]}
    body = publish.render(run, lambda rel, raw: f"U/{rel}{'?raw' if raw else ''}",
                          {"Saved/gif": "diff/r1/saved/side-by-side.gif"})
    assert body.startswith(publish.MARKER)
    assert body.index("**Saved**") < body.index("<details>") < body.index("**Home**")
    assert publish.title("BookmarksNavKey") == "Bookmarks"
    assert publish.title("TopicDetailRoute") == "Topic detail"
    assert "changed (after step 1)" in body
    assert 'src="U/diff/r1/saved/side-by-side.gif?raw"' in body
    assert "tap “Saved”" in body


# ---- saved paths and the plan ------------------------------------------------------------------
def test_paths_are_saved_per_app_and_screen(tmp_path: Path) -> None:
    repo = tmp_path / "app"
    repo.mkdir()
    ws = Workspace(tmp_path / "home", repo)
    ws.save_path("pkg", "Saved", [{"action": "tap", "label": "Saved"}])
    ws.save_path("pkg", "Topic", [{"action": "back"}])
    assert ws.saved_paths()["pkg"]["Saved"] == [{"action": "tap", "label": "Saved"}]
    assert set(ws.saved_paths()["pkg"]) == {"Saved", "Topic"}


def test_the_plan_lists_sign_in_screens_without_recording_them(tmp_path: Path) -> None:
    repo = tmp_path / "app"
    repo.mkdir()
    rec = Recorder(tmp_path / "home", repo, log=lambda _m: None)
    report = Report("a", "b", "android", "native-compose", PrClass.DIRECT, picks=[
        Pick("Saved", "screen", "direct", 1, "", "Saved.kt", 3, ["Saved"], ["Saved"]),
        Pick("Account", "screen", "shared", 2, "sign_in", "Acc.kt", 1, ["X", "Account"], ["X"])])
    run = type("R", (), {"notes": []})()
    plan = rec._plan(report, run)
    assert [(j.name, j.status) for j in plan] == [("Saved", NOT_COMPARED),
                                                  ("Account", NEEDS_SIGN_IN)]
    assert plan[0].file == "Saved.kt"


def test_a_shell_change_records_app_start(tmp_path: Path) -> None:
    repo = tmp_path / "app"
    repo.mkdir()
    rec = Recorder(tmp_path / "home", repo, log=lambda _m: None)
    run = type("R", (), {"notes": []})()
    plan = rec._plan(Report("a", "b", "android", "x", PrClass.SHELL), run)
    assert [(j.name, j.how) for j in plan] == [("App start", "launch")]


def test_matching_screenshots_mean_no_visible_change() -> None:
    journey = Journey("Saved")
    Recorder._compare(journey, [(b"x", True), (b"y", True)], [(b"x", True), (b"y", True)])
    assert journey.status == SAME
    assert journey.shots == 2
    assert journey.differ == []


# ---- iOS and links -----------------------------------------------------------------------
class AskingPhone(FakePhone):
    """After a link, iOS asks "Open in …?" before the app comes forward."""

    def __init__(self) -> None:
        super().__init__()
        self.asking = False

    def elements(self) -> tuple[Element, ...]:
        if self.asking:
            return (Element(0, "Alert", text="Open in “App”?", bounds=(100, 1000, 980, 1200)),
                    Element(1, "Button", text="Cancel", clickable=True,
                            bounds=(100, 1200, 540, 1300)),
                    Element(2, "Button", text="Open", clickable=True,
                            bounds=(540, 1200, 980, 1300)))
        return super().elements()

    def tap(self, x: int, y: int) -> None:
        if self.asking and x > 540:
            self.asking = False
            self.screen = "saved"
            return
        super().tap(x, y)


def test_an_open_step_answers_the_ios_question() -> None:
    phone = AskingPhone()
    opened: list[str] = []

    def opener(url: str) -> None:
        opened.append(url)
        phone.asking = True

    clock = Clock()
    Runner(phone, sleep=clock.sleep, clock=clock, opener=opener).run(
        Step("open", url="app://saved"))
    assert opened == ["app://saved"]
    assert phone.screen == "saved"
    assert not phone.asking


def test_an_open_step_needs_a_device_that_opens_links() -> None:
    with pytest.raises(DeviceError, match="cannot open links"):
        runner(FakePhone()).run(Step("open", url="app://x"))


def test_the_newest_iphone_comes_from_the_newest_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    listed = {"runtimes": [
        {"identifier": "rt.26", "version": "26.5", "platform": "iOS",
         "supportedDeviceTypes": [{"name": "iPhone 17", "identifier": "dt.17"}]},
        {"identifier": "rt.27", "version": "27.2", "platform": "iOS",
         "supportedDeviceTypes": [{"name": "iPhone 18 Pro", "identifier": "dt.18p"},
                                  {"name": "iPhone 18", "identifier": "dt.18"},
                                  {"name": "iPhone Air", "identifier": "dt.air"}]}]}
    monkeypatch.setattr(ios, "simctl", lambda *a, **k: json.dumps(listed).encode())
    assert ios.newest() == ("rt.27", "dt.18p")


def test_ios_builds_find_the_app_scheme_and_bundle(tmp_path: Path) -> None:
    products = tmp_path / "Build/Products/Debug-iphonesimulator"
    for name, kind in (("Wiki", "APPL"), ("WikiTests", "BNDL")):
        app = products / f"{name}.app"
        app.mkdir(parents=True)
        (app / "Info.plist").write_bytes(plistlib.dumps(
            {"CFBundleIdentifier": f"org.{name}", "CFBundlePackageType": kind,
             "CFBundleURLTypes": [{"CFBundleURLSchemes": ["wiki"]}]}))
    built = xcode._app(tmp_path, "Wiki", 1.0)
    assert (built.bundle_id, built.path.name) == ("org.Wiki", "Wiki.app")
    assert xcode.url_schemes(built.path) == ["wiki"]


def test_settle_waits_past_the_launch_screen_of_a_slow_app() -> None:
    phone = FakePhone()
    clock = Clock()
    phone.screen = "splash"
    real = phone.observe

    def observe(screenshot: bool = True) -> Observation:
        if clock.now >= 4.0:
            phone.screen = "home"
        return real(screenshot)

    phone.observe = observe  # type: ignore[method-assign]
    runner = Runner(phone, sleep=clock.sleep, clock=clock)
    assert runner.settle(b"splash", 30.0) == b"home"
    assert runner.settled
    assert clock.now == pytest.approx(5.4)        # home at 4.2, then 1 s still


def test_settle_still_settles_when_the_app_was_already_up() -> None:
    clock = Clock()
    runner = Runner(FakePhone(), sleep=clock.sleep, clock=clock)
    assert runner.settle(b"home", 5.0) == b"home"
    assert runner.settled


# ---- control screens ----------------------------------------------------------------------------
def test_controls_are_saved_screens_the_change_does_not_reach(tmp_path: Path) -> None:
    repo = tmp_path / "app"
    repo.mkdir()
    rec = Recorder(tmp_path / "home", repo, log=lambda _m: None)
    rec.ws.save_path("pkg", "Saved", [{"action": "tap", "label": "Saved"}])
    rec.ws.save_path("pkg", "Topic", [{"action": "tap", "label": "A"},
                                      {"action": "tap", "label": "B"}])
    rec.ws.save_path("pkg", "Home", [])
    rec.ws.save_path("pkg", "Search", [{"action": "tap", "label": "Search"}])
    report = Report("a", "b", "android", "x", PrClass.DIRECT, picks=[
        Pick("Saved", "screen", "direct", 0, "", "Saved.kt", 3, ["Saved"], ["Saved"])])
    run = type("R", (), {"notes": [], "app": "pkg", "journeys": rec._plan(report, type(
        "R", (), {"notes": []})())})()
    chosen = rec._controls(report, run)
    assert [(j.name, j.kind) for j in chosen] == [("Home", CONTROL), ("Search", CONTROL)]
    shell = Report("a", "b", "android", "x", PrClass.SHELL)
    assert rec._controls(shell, run) == []
    rec.controls = 0
    assert rec._controls(report, run) == []


def test_an_unexpected_change_leads_the_comment() -> None:
    run = {"id": "r1", "base": "a" * 40, "head": "b" * 40, "platform": "android",
           "pr_class": "direct", "version": "0.1", "seconds": {},
           "journeys": [
               {"name": "Saved", "why": "its own code changed", "status": "changed",
                "differ": [1], "detail": "", "steps": [], "files": {}},
               {"name": "Home", "kind": "control", "why": "not reached", "steps": [],
                "status": "unexpected change", "detail": "", "files": {}},
               {"name": "Search", "kind": "control", "why": "not reached", "steps": [],
                "status": "no visible change", "detail": "", "files": {}}]}
    body = publish.render(run, lambda rel, raw: rel, {})
    assert body.index("**Unexpected change:**") < body.index("**Home**") < body.index("**Saved**")
    assert "expected unchanged: Search (no visible change)" in body
    assert "<details>" not in body


def test_a_screen_found_to_need_sign_in_costs_no_model_call_the_next_time(
        tmp_path: Path) -> None:
    repo = tmp_path / "app"
    repo.mkdir()
    asked: list[object] = []

    def answer(r: object) -> dict[str, object]:
        asked.append(r)
        return {"move": "give_up", "element": -1, "needs_sign_in": True,
                "reason": "needs a wallet"}

    rec = Recorder(tmp_path / "home", repo, log=lambda _m: None)
    rec._llm = FakeLLM(answer)
    device = type("D", (), {"fresh": lambda self, app: None,
                            "launch": lambda self, app: None})()
    run = type("R", (), {"app": "pkg", "platform": "android"})()
    wallet = Journey("WalletDetails")
    first = rec._path(run, wallet, device, runner(FakePhone()), {})
    again = rec._path(run, wallet, device, runner(FakePhone()), {})
    assert first.needs_sign_in
    assert again.needs_sign_in
    assert len(asked) == 1
    assert "earlier run" in again.why
    rec.ws.save_path("pkg", "WalletDetails", [])      # a saved path clears the note
    assert rec.ws.needs_sign_in() == {"pkg": {}}


# ---- getting nearer before searching -------------------------------------------------------
def test_the_search_starts_on_a_saved_opener_and_keeps_the_way_there(tmp_path: Path) -> None:
    phone = FakePhone()
    rec = Recorder(tmp_path / "home", tmp_path, log=lambda _m: None)
    rec.ws.save_path("pkg", "SavedScreen", [Step("tap", "Saved").to_dict()])
    seen: list[str] = []

    def answer(r: object) -> dict[str, object]:
        seen.append(phone.screen)
        return {"move": "done", "element": -1, "needs_sign_in": False, "reason": "here"}

    rec._llm = FakeLLM(answer)
    device = type("D", (), {"fresh": lambda self, app: setattr(phone, "screen", "home"),
                            "launch": lambda self, app: None})()
    run = type("R", (), {"app": "pkg", "platform": "android"})()
    detail = Journey("SavedDetail", openers=["Elsewhere", "SavedScreen"])
    found = rec._path(run, detail, device, runner(phone), {}, tmp_path / "run", "base", 5)
    assert seen == ["saved"]                              # asked once the opener was open
    assert found.steps == [Step("tap", "Saved")]          # the way there is part of the path
    prefix = rec.llm.requests[0].prefix                   # type: ignore[attr-defined]
    assert "Elsewhere, SavedScreen" in prefix
    assert "starts on `SavedScreen`" in prefix
    log = json.loads((tmp_path / "run" / "saveddetail" / "explore-base.json").read_text())
    assert log["started_on"] == "SavedScreen"
    assert log["moves_allowed"] == 5
    assert log["tried"][0]["move"] == "done"
    assert "No saved updates" in log["tried"][0]["on_screen"]
    assert rec.ws.saved_paths()["pkg"]["SavedDetail"] == [Step("tap", "Saved").to_dict()]


def test_every_move_is_kept_when_a_search_fails() -> None:
    llm = FakeLLM(lambda _r: {"move": "back", "element": -1, "needs_sign_in": False,
                              "reason": "wrong place"})
    found = Explorer(llm, runner(FakePhone()), [40]).find(Goal("X"), lambda: None, moves=2)
    assert found.steps is None
    assert found.why == "not reached in 2 moves"
    assert [t.get("step") for t in found.tried[:-1]] == ["back"] * found.calls
    assert found.tried[-1] == {"end": "not reached in 2 moves"}


def test_the_budget_is_shared_over_the_screens_left_to_search(tmp_path: Path) -> None:
    rec = Recorder(tmp_path / "home", tmp_path, log=lambda _m: None)
    rec.ws.save_path("pkg", "Known", [])
    run = type("R", (), {"app": "pkg"})()
    five = [Journey(f"S{n}") for n in range(5)]
    assert rec._share(run, five) == 8                     # 40 calls over 5 searches
    assert rec._share(run, [*five[:1], Journey("Known")]) == MAX_STEPS   # a saved one is free
    rec.budget[0] = 6
    assert rec._share(run, five) == MIN_STEPS             # never below a useful search


def test_a_screen_that_opens_another_is_searched_first() -> None:
    order = openers_first([Journey("Detail", openers=["List"]), Journey("Other"),
                           Journey("List", openers=["Home"])])
    assert [j.name for j in order] == ["List", "Detail", "Other"]


def test_screens_that_open_each_other_start_with_the_one_that_opens_the_most() -> None:
    # a hub and its tabs: every screen opens another, so "opens one" orders nothing
    order = openers_first([
        Journey("Results", openers=["Game", "Team", "Round"]),
        Journey("Team", openers=["Results", "Standings", "Round"]),
        Journey("Standings", openers=["Round"]),
        Journey("Game", openers=["Results", "Round"]),
        Journey("Round", openers=["Calendar", "List"])])
    assert order[0].name == "Round"                       # it opens all four others
    assert [j.name for j in order[1:3]] == ["Results", "Team"]   # each opens two


def fake_regions(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Any two different screenshots differ in one box; no ffmpeg needed."""
    monkeypatch.setattr(regions, "grid", lambda a, b: (a, b))
    monkeypatch.setattr(regions, "boxes", lambda g, top=0.0, ignore=(): [(0, 0, 10, 10)])
    monkeypatch.setattr(regions, "draw", lambda png, found, dest: dest)


def test_a_control_is_judged_on_its_own_screen_not_the_screens_on_the_way(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_regions(monkeypatch, tmp_path)
    before = [(b"home", True), (b"saved", True)]
    on_the_way = [(b"home, new title", True), (b"saved", True)]   # the launch screen changed
    control = Journey("Saved", CONTROL)
    Recorder._compare(control, before, on_the_way, here=tmp_path, own_only=True)
    assert control.status == SAME
    assert control.differ == []
    assert control.on_the_way == [0]
    assert "changes" not in control.files                 # no "what changed" picture
    assert "on the way" in control.detail
    target = Journey("Home")                              # a screen the PR changes: every step
    Recorder._compare(target, before, on_the_way, here=tmp_path)
    assert target.status == CHANGED
    assert target.differ == [0]
    itself = Journey("Saved", CONTROL)                    # the control screen itself changed
    Recorder._compare(itself, before, [(b"home", True), (b"saved, moved", True)],
                      here=tmp_path, own_only=True)
    assert itself.status == CHANGED
    assert itself.differ == [1]


def test_a_saved_path_is_forgotten_after_failing_in_two_runs_in_a_row(tmp_path: Path) -> None:
    ws = Workspace(tmp_path / "home", tmp_path)
    ws.save_path("pkg", "Round", [{"action": "tap", "label": "Round 3, 2 hours ago"}])
    assert ws.path_failed("pkg", "Round") == 1
    assert "Round" in ws.saved_paths()["pkg"]             # one bad day keeps it
    ws.path_worked("pkg", "Round")                        # a replay that works clears the count
    assert ws.path_failed("pkg", "Round") == 1
    assert ws.path_failed("pkg", "Round") == STALE_RUNS
    assert "Round" not in ws.saved_paths()["pkg"]         # stale: forgotten
    assert ws.stale().get("pkg", {}) == {}
    ws.save_path("pkg", "Round", [])                      # found again: a fresh start
    assert "Round" not in ws.stale().get("pkg", {})


def test_a_stale_opener_is_skipped_for_the_next_one_and_not_tried_again(tmp_path: Path) -> None:
    phone = FakePhone()
    logs: list[str] = []
    rec = Recorder(tmp_path / "home", tmp_path, log=logs.append)
    rec.ws.save_path("pkg", "Gone", [Step("tap", "Live event, 2 hours ago").to_dict()])
    rec.ws.save_path("pkg", "SavedScreen", [Step("tap", "Saved").to_dict(),
                                            Step("back").to_dict(), Step("tap", "Saved").to_dict()])
    rec._llm = FakeLLM(lambda _r: {"move": "done", "element": -1, "needs_sign_in": False,
                                   "reason": "here"})
    launches: list[str] = []
    device = type("D", (), {"fresh": lambda self, app: setattr(phone, "screen", "home"),
                            "launch": lambda self, app: launches.append(app)})()
    run = type("R", (), {"app": "pkg", "platform": "android"})()
    first = Journey("A", openers=["Gone", "SavedScreen"])  # Gone is nearer, but stale
    found = rec._path(run, first, device, runner(phone), {}, tmp_path / "run", "base", 5)
    assert found.steps is not None
    assert found.steps[0] == Step("tap", "Saved")
    assert rec.broken == {"Gone"}
    assert rec.ws.stale()["pkg"] == {"Gone": 1}
    assert any("could not start on Gone" in line for line in logs)
    logs.clear()
    second = Journey("B", openers=["Gone", "SavedScreen"])
    rec._path(run, second, device, runner(phone), {}, tmp_path / "run", "base", 5)
    assert not any("Gone" in line for line in logs)       # not tried again in this run
    assert rec.ws.stale()["pkg"] == {"Gone": 1}           # counted once per run


def test_a_saved_path_that_failed_counts_as_a_search_in_the_budget(tmp_path: Path) -> None:
    rec = Recorder(tmp_path / "home", tmp_path, log=lambda _m: None)
    for name in ("Fresh", "Broken", "Shaky"):
        rec.ws.save_path("pkg", name, [])
    rec.broken.add("Broken")                              # failed in this run
    rec.ws.path_failed("pkg", "Shaky")                    # failed in the last run
    rec.budget[0] = 24
    run = type("R", (), {"app": "pkg"})()
    left = [Journey("Fresh"), Journey("Broken"), Journey("Shaky"), Journey("New")]
    assert rec._share(run, left) == 8                     # 24 over 3: all but Fresh may search


def test_controls_prefer_saved_paths_that_have_not_failed_lately(tmp_path: Path) -> None:
    repo = tmp_path / "app"
    repo.mkdir()
    rec = Recorder(tmp_path / "home", repo, log=lambda _m: None)
    rec.ws.save_path("pkg", "Short", [])
    rec.ws.save_path("pkg", "Long", [{"action": "tap", "label": "A"}])
    rec.ws.save_path("pkg", "Longer", [{"action": "tap", "label": "A"},
                                       {"action": "tap", "label": "B"}])
    rec.ws.path_failed("pkg", "Short")
    report = Report("a", "b", "android", "x", PrClass.DIRECT)
    run = type("R", (), {"notes": [], "app": "pkg", "journeys": []})()
    assert [j.name for j in rec._controls(report, run)] == ["Long", "Longer"]


def test_no_launches_are_spent_once_the_model_budget_is_gone(tmp_path: Path) -> None:
    rec = Recorder(tmp_path / "home", tmp_path, log=lambda _m: None)
    rec.ws.save_path("pkg", "Opener", [])
    rec.budget[0] = 0
    launches: list[str] = []
    device = type("D", (), {"fresh": lambda self, app: None,
                            "launch": lambda self, app: launches.append(app)})()
    run = type("R", (), {"app": "pkg", "platform": "android"})()
    found = rec._path(run, Journey("X", openers=["Opener"]), device, runner(FakePhone()), {})
    assert found.steps is None
    assert "budget" in found.why
    assert launches == []

# thennow requirements

thennow shows what a pull request changes on screen. It finds the screens a PR touches,
records the same journey on the base build and the PR build, and posts the two videos side
by side on the PR. It runs on the developer's own machine.

Status: requirements only, no code yet. Written 2026-12-10 after a
[feasibility test](docs/feasibility/README.md) on 30 real PRs and a
[reuse check](docs/REUSE.md) of the journey packages.

## 1. Who it is for

- **PR author:** attaches proof of a UI change without recording by hand.
- **Reviewer:** sees the change without checking out and building the branch.
- **Coding agent:** attaches proof to a PR it wrote (from V3).

## 2. How a run goes

```
thennow run --pr 123
```

1. **Read the diff** between the PR's base and head.
2. **Find candidate screens** by walking from the changed code to screen definitions.
3. **Pick journeys**: up to 5 screens, ranked, each with the reason it was picked.
4. **Build** the base and head apps. The base build is cached by commit.
5. **Record** each journey on both builds, on one headless emulator or simulator.
6. **Compare** the two runs and mark each journey "changed" or "no visible change".
7. **Stitch** before and after side by side, as MP4 and GIF.
8. **Post** one PR comment, updated in place on later runs.
9. **Clean up** local files once the upload is confirmed.

There is no `init` step and no map of the whole app. Each run looks only at code the PR
touches, and saves what it learns for the next run.

## 3. Platforms in V1

| Platform | UI toolkits |
|---|---|
| Android | Compose, Views/XML |
| iOS | SwiftUI, UIKit |
| Cross-platform | React Native, Flutter |

A cross-platform app is recorded on one platform per run. The user picks which.

## 4. Finding the screens

The feasibility test set these rules. Numbers in brackets are from that test.

**R1. The walk finds candidates. It does not judge.** It answers "which screens run this
code". Whether they look different is answered by recording both builds. [4 of 6 no-visual
PRs in one app still reached screens.]

**R2. Symbol level, not file level.** Map each changed line to its enclosing declaration
and follow references to that symbol. [A file-level walk reached 1,354 of 2,005 files.]

**R3. Run at the PR head commit, once per platform.** Resolve platform files (`.ios`,
`.android`, `.native`, `.web`) for the platform being recorded. [Mixing platforms inflated
a result from 3 screens to 22.]

**R4. Every PR gets one class:**

| Class | Meaning | What thennow does |
|---|---|---|
| Direct | A screen's own file changed | Record those screens |
| Shared | Changed code is used by several screens | Rank, record the top few, say how many more use it |
| Shell | Change is above the navigation graph: app bar, theme, drawer, tab bar | Record the start screen and one or two others, labelled "app shell" |
| No source change | Dependency bump, strings, assets | Record the start screen, labelled "possible change" |
| None | Only CI, docs, tests, or code outside the app | Say "no visual impact" and stop |

**R5. Rank and cap shared code.** Shortest chain first, collapse entries that show the same
view, stop at 5. Never list dozens of screens. [A formatter reached 52 of 82 screens.]

**R6. Targets are more than navigation destinations.** Dialogs, sheets, popovers, the
composer, drawers and the logged-out flow count as screens. [About 40 of 111 entries in
Ice Cubes are local sheets and links outside the router.]

**R7. Cheap filters come first.** A diff that only touches comments, imports, test tags,
preview code or test folders is class None.

**R8. Use hints the repo already has.** Screenshot-test images changed in the PR name what
changed. The PR title and description are shown next to the picks.

**R9. Always show why.** Each pick prints its chain, for example
`PriceFormatter → CartRow → CartScreen`.

**R10. AI is the fallback, not the method.** A model is asked only when the static walk
finds no screen for a change that is plainly UI code.

## 5. Reaching a screen

This is the hard half. Most screens have no deep link, many apps open on a login screen,
and many changes show only in a certain state.

**R11. Try in this order:** a saved path from an earlier run, a deep link or route found in
source, the navigation path from the screen graph replayed as taps, then the AI explorer
with that screen as its goal.

**R12. Save every path that works**, keyed by app and screen, so the next PR that touches
the screen needs no AI.

**R13. Signed out only.** thennow never signs in to the app under test. It records what
a signed-out user can reach. A demo or fake-data build variant is fine when the project has
one, because no sign-in is involved.

**R14. If a screen cannot be recorded, say so.** The comment lists it as "needs sign-in"
or "could not reach", with the step that failed. It is never dropped silently.

**R15. Record the default state and name the state the change may need** (locale, offline,
empty list, a specific item) when the diff makes that clear. Extra states are not recorded
in V1.

## 6. Recording and comparing

**R16. Same start for both builds:** clean snapshot, animations off, fixed locale and
clock, clean status bar.

**R17. Same steps for both builds.** Steps are recorded on base and replayed on head. A
step that fails on head but passed on base is reported as a finding.

**R18. Wait for elements, never sleep.**

**R19. One device at a time**, headless. Video at 720p, 15 fps, with a bitrate cap.

**R20. Output per journey:** `before.mp4`, `after.mp4`, a side-by-side MP4, and a GIF.

**R21. Basic change check.** A screenshot is taken at the end of each step on both builds
and the pairs are compared. A journey is "no visible change" only when every pair matches.
Anything else is "changed". If the comparison could not run, the status is "not compared".
There are no boxes, no masking of noisy regions and no AI here; those are V2.

## 7. Posting

**R22. One comment per PR**, updated in place. It has a row per journey with the reason,
the status, the GIF and a link to the MP4. Journeys with no visible change are collapsed.
It lists anything that needs sign-in, was not reached or was not verified.

**R23. Media goes to an orphan branch** (`thennow-media`) in the same repository, so no
server or account is needed. Other publishers are plugins.

**R24. `--no-post` keeps everything local** and opens a local HTML report.

## 8. Cleanup

**R25. After a confirmed upload, remove** videos, the base worktree, thennow's own build
outputs, the uploaded-media checkout and the test app, and shut the device down.

**R26. Keep** the headless device with its snapshot, and the cache of base builds and
saved paths. `thennow clean --all` removes those too.

**R27. If the upload is not confirmed, delete nothing** and print where the files are.

**R28. On a crash or Ctrl-C**, shut the device down and remove the worktree. Keep
recordings made so far.

**R29. Touch only thennow's own folder** (`~/.thennow/`). Never the user's build folders.

## 9. Prerequisites

`thennow doctor` checks these and prints what is missing.

| For | Needed |
|---|---|
| All | `git`, `gh` (signed in), `ffmpeg`, Python 3.12+, about 10 GB free disk |
| Android | JDK 17+, Android SDK with platform-tools and emulator, one arm64 system image |
| iOS | macOS, Xcode with command-line tools, one simulator runtime |
| Flutter, React Native | That toolchain, plus the Android or iOS row |
| AI fallback | Claude Code signed in. No API key |

`thennow setup android` and `thennow setup ios` create the headless device and its snapshot.

## 10. Configuration

None is required. An optional `thennow.yml` holds what cannot be read from the project:
the build variant to use and screens to skip.

## 11. Budgets

Enforced in code. Going over is a bug.

| | Target |
|---|---|
| Screen finding | Under 30 s |
| Recording, per journey, both builds | Under 2 min |
| Whole run, warm, not counting the two app builds | Under 5 min |
| AI tokens | 0 when paths are saved or found statically; a hard cap per run otherwise |
| Extra RAM | Under 4 GB |
| Files left after cleanup | Device, snapshot and cache only |

App build time belongs to the app. thennow builds one variant of one module, caches the
base build, and reports build time separately.

## 12. Reliability rules

1. Code decides what to record. Replays do the driving. AI only fills gaps.
2. Fail closed: no claim without proof. "Could not verify" is said plainly.
3. Same input gives the same result.
4. Every release must pass the evaluation set (section 14) and the budgets.

## 13. Privacy and safety

- Everything runs locally. Source code leaves the machine only in the AI fallback, and
  then only the changed hunks and the pruned screen text.
- Emulators and simulators only, never a physical device.
- thennow only acts inside the app under test. It does not sign in, pay, post or message.

## 14. Evaluation set

The 30 PRs from the feasibility test are the first golden set for screen finding. They
need no device. Each platform adds PRs for its own toolkit before it counts as supported.

Recording is measured on what each app shows signed out. Bluesky's native app and most of
Ice Cubes are behind sign-in, so they stay in the set for screen finding and other apps are
added for recording.

Measured per release: screens found, screens missed, average screens reported per PR, time
to find, journeys reached, journeys recorded on both builds, and files left behind.

## 15. Architecture

A small core runs the pipeline. Everything specific is a plugin.

| Plugin kind | V1 plugins |
|---|---|
| Screen reader | Compose, Views, SwiftUI, UIKit, Flutter, React Native (from `mobile-screen-graph`) |
| Builder | Gradle, xcodebuild, Flutter |
| Device | Android emulator, iOS simulator |
| Publisher | GitHub, local HTML |
| Model | Claude Code login (from `journey_core.llm`) |

One JSON report per run is the source of truth. The PR comment and the HTML report are
rendered from it. One cache holds base builds, saved paths and model answers, keyed by
hashes.

thennow is written in Python 3.12+ because the packages it reuses are. See
[docs/REUSE.md](docs/REUSE.md).

## 16. Out of scope

Signed-in flows: anything that needs an account in the app under test.

Also out: AI verdicts on whether a change matches the PR's intent, the edge-case matrix (dark mode,
font scale, RTL, rotation), accessibility and performance comparison, linking changed
pixels back to code, fix suggestions, generated regression tests, and risk scores.

## 17. Decisions

Decided on 2026-12-10:

- V1 includes the basic change check (R21).
- V1 is signed out only (R13).
- The licence is Apache-2.0.

Still open:

1. **What drives iOS?** `simctl` can record and open URLs but cannot tap. Options are
   Maestro, WebDriverAgent or XCUITest. Decide when the iOS phase starts.
2. **How the journey packages are consumed:** published versions, or git references.

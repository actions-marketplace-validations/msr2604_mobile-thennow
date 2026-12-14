# thennow

Before and after videos of the mobile screens a pull request changes.

thennow reads a PR's diff, finds the screens it touches, records the same journey on the
base build and the PR build, and posts both side by side on the PR. It runs on your own
machine with a headless emulator or simulator.

**Status:** Phases 1, 3 and 4 in progress, Phase 2 done on Android (React Native and
Flutter), React Native and Flutter on iOS too. The screen finder works without a device. The recorder builds both versions
(Gradle, or xcodebuild for the simulator) and records on a headless emulator or simulator.
React Native apps are built with a bundled production JavaScript bundle, so no Metro server
is needed. Flutter apps are built with the Flutter version the project pins: profile APKs on
Android, debug builds on the iOS simulator (the only kind it runs, so a small "DEBUG" banner
shows in both videos).
Taps on iOS wait for journey-walker's iOS driver. V1 records signed-out screens only.
V2 is done: changed areas are boxed; what changes by itself between recordings of the same
build (a clock, a live feed) is left out; and 2 screens the PR should not touch are
replayed as an alarm. On 20 real PRs it raised 0 false alarms
([docs/eval/v2-check.md](docs/eval/v2-check.md)).

```bash
make setup
.venv/bin/thennow doctor                    # what the machine still needs
.venv/bin/thennow screens --pr 123          # name the screens; or --diff BASE..HEAD
.venv/bin/thennow run --pr 123              # record them and post one PR comment
.venv/bin/thennow run --diff main..my-branch --no-post   # local page instead
.venv/bin/thennow path --repo . --app ID --screen NAME --steps "tap:Next,open:app://x"
.venv/bin/thennow path --repo . --app ID --screen NAME --start   # the screen the app opens on
.venv/bin/thennow clean                     # drop old runs from ~/.thennow
```

A run needs git, the GitHub CLI (signed in), ffmpeg, the Android SDK with one emulator
image, and Java 17. To reach a screen no earlier run saved a path for, it asks Claude
through the Claude Code CLI, which must be signed in (`claude auth login`); no API key is
used. Paths that work are saved, so later runs replay them without the model.

Results on 30 real pull requests: [docs/eval/phase-0.md](docs/eval/phase-0.md).

- [REQUIREMENTS.md](REQUIREMENTS.md): what it must do
- [ROADMAP.md](ROADMAP.md): versions and build order
- [docs/feasibility/](docs/feasibility/README.md): test of the core idea on 30 real PRs
- [docs/REUSE.md](docs/REUSE.md): what it reuses from the journey packages

## Licence

[Apache License 2.0](LICENSE). Copies must keep the [NOTICE](NOTICE) file.

# Working on thennow

## Set up

```bash
git clone https://github.com/msr2604/mobile-thennow && cd mobile-thennow
make setup      # a local .venv with everything
make check      # lint, types and tests: what CI runs
```

You need Python 3.12 or newer and ffmpeg. The tests need no device and no network, and
take under a minute.

## Where things are

```mermaid
flowchart LR
    cli["cli.py<br>the thennow command"] --> run["run.py<br>puts the steps in order"]
    run --> finder["finder.py<br>diff → screens"]
    run --> plan["plan.py<br>Claude reads the change"]
    run --> builds["builds.py<br>the app at each commit"]
    run --> session["session.py<br>one device, one app"]
    run --> ways["ways.py<br>the way to a screen"]
    run --> verdict["verdict.py<br>what a run may claim"]
    cli --> publish["publish.py<br>the comment, the page"]
    publish --> verdict
```

| Folder or file | What it holds |
|---|---|
| `finder.py`, `paths.py`, `walk.py`, `surfaces.py`, `lang/` | Finding screens. `lang/` has one reader per language (Kotlin and Java, Swift and Objective-C, Dart, JavaScript) |
| `resources.py`, `boards.py` | From a changed Android resource, storyboard or xib to the code that uses it |
| `plan.py` | Claude's reading of the change, and how it is merged with the finder's |
| `apps.py`, `build/` | One `Kind` per platform and toolkit: how to build it, which device runs it |
| `device/` | The Android emulator and the iOS simulator, behind one `Device` interface |
| `reach.py`, `ways.py` | Tapping to a screen: replaying saved steps, or exploring with Claude |
| `session.py`, `run.py` | Recording on base and head |
| `regions.py`, `media.py` | Comparing pictures, making videos |
| `verdict.py` | **Every rule** that turns recordings into a status |
| `publish.py` | The pull request comment and the local page |
| `agent/` | Background jobs, the push hook, `watch`. The core does not import it |
| `eval/` | Scores the finder on real pull requests (`python eval/run.py`) |
| `examples/hello` | A tiny Android app that this repository's own pull requests are recorded on |

## Rules of the house

- **Fail closed.** A new case that thennow cannot judge becomes "could not check", never
  "no change". Statuses are set in `verdict.py` and nowhere else.
- **The core knows no platform.** `run.py`, `session.py`, `ways.py` and `verdict.py` never
  name Android, iOS or a toolkit. That lives in `apps.py`, `build/` and `device/`. A test
  checks it.
- **Tests read real files.** A finder test writes a small app into a temporary folder.
  A recorder test uses a stand-in device. No test needs an emulator.
- **Plain words.** Messages a user sees say what happened and what to do next.

## The Action's installs

What the GitHub Action installs is listed in `action-deps/`, as exact versions with
checksums. After changing a dependency in `pyproject.toml`, or the Claude Code version, run
`make lock` (it needs `uv` and `npm`).

## Trying a change for real

- The finder alone: `thennow screens --repo ../some-app --diff main..my-branch`
- A whole run, no posting: `thennow run --repo ../some-app --diff main..my-branch --no-post`
- The GitHub Action: a pull request that touches `examples/` or `action.yml` runs it on
  the example app.

## Releasing

One time: on PyPI, add a trusted GitHub publisher for `mobile-thennow` (owner `msr2604`,
repository `mobile-thennow`, workflow `release.yml`, environment `pypi`). In GitHub
*Settings → Environments*, `pypi` has a required reviewer.

Each release:

1. Set `__version__` in `src/thennow/__init__.py`, and add the version to `CHANGELOG.md`
   and `CITATION.cff`.
2. Publish a GitHub release tagged like `v1.0.0`. The workflow tests and builds, then
   waits for approval in the Actions tab before it publishes to PyPI.
3. Move the `v1` tag to the release, so `uses: msr2604/mobile-thennow@v1` gets it.

## Not done yet

- iOS on GitHub Actions
- iOS strings and asset catalogs, and Flutter `.arb` files, traced to the screens that use them
- Comments on pull requests from forks

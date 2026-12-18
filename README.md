# thennow

**See what your pull request changes in the app, before you merge it.**

thennow reads a pull request and works out which screens of your mobile app it changes.
It then builds the app twice, before and after the change, opens those screens on an
emulator or simulator, and posts the pictures and videos on the pull request.

| Before | After |
|---|---|
| <img src="docs/images/example-before.png" width="220"> | <img src="docs/images/example-after.png" width="220"> |

*A real comment from thennow: a pull request made the About text bigger. thennow found
the About screen, tapped "About" to get there, and showed both versions.*

Works with Android and iOS apps: native (Views, Compose, UIKit, SwiftUI), React Native
and Flutter.

> **Status: early.** It works end to end, but there is no release yet. The install
> commands below will work once v1 is published.

## How it works

1. **Find the screens.** thennow reads the code change. Claude also reads it, and the two
   answers are put together.
2. **Build twice.** One build from before the change, one from after.
3. **Go to each screen.** It starts its own hidden emulator (or simulator) and taps its
   way to each screen. Paths that work are saved, so later runs are faster.
4. **Compare.** It records each screen on both builds and checks what really changed.
   Things that move by themselves, like a clock, are ignored.
5. **Post.** One comment on the pull request: pictures and a video for screens that
   changed, and a clear list of anything it could not check.

thennow never says "no change" unless it really compared every screen it picked.

## Get started

Pick one:

- **On GitHub (Android):** add one workflow file and every pull request gets a comment.
  Nothing to install. 👉 [docs/use/github-actions.md](docs/use/github-actions.md)
- **On your Mac (Android or iOS):** `thennow setup` installs what is missing, and asks first.
  👉 [docs/use/mac.md](docs/use/mac.md)

On a Mac, a run looks like this:

```bash
cd my-app
thennow run --pr 123                           # record and comment on pull request 123
thennow run --diff main..my-branch --no-post   # just open a local page
thennow run --pr 123 --platform ios            # an iOS app, on the simulator
```

### What you need

- Python 3.12 or newer
- git and the GitHub CLI (`gh auth login`)
- Claude Code, signed in (`claude auth login`). thennow uses your Claude login, never an
  API key.
- For Android: Java 17, the Android SDK, ffmpeg. `thennow setup` installs these.
- For iOS: a Mac with Xcode. No iPhone needed.

## Good to know

- **Signed-out screens only.** thennow never signs in to your app. Screens behind a login
  are listed as "could not check".
- **Up to 5 screens** per pull request.
- **It builds in a clean copy** of your repository. Files that are not in git, such as
  `google-services.json`, have to be put there with `--setup` (a command it runs first).
- **Your devices are safe.** It always starts its own emulator or simulator and never
  touches one you have open or a phone on a cable.
- **A run takes about 10 to 20 minutes**, mostly building. Builds are cached, so the next
  run is faster.
- **Already have the apps built?** Pass them in: `--base-apk base.apk --head-apk head.apk`.
- **Pull requests from forks** are not built on your Mac unless you add `--trust-pr`:
  building runs their code as you. Read them first.

## For coding agents

An agent such as Claude Code can check its own work before it opens a pull request:

```bash
thennow verify --json result.json   # check the work in this folder, committed or not
thennow start                       # the same, in the background
thennow status                      # is it done? what did it find?
thennow mcp                         # the same tools over MCP
```

`verify` exits with 0 when done, 3 when something changed that should not have, and 4
when it could not check. See [skills/thennow](skills/thennow/SKILL.md).

To give Claude Code the MCP tools for one app:

```bash
claude mcp add thennow -- thennow mcp --repo /path/to/app
```

The agent can only record that one folder. A setup command or build arguments are set
here (`--setup`, `--build-arg`), never by the agent, and it writes a local page unless the
agent asks to post.

## How well it works

- It named 81% of the screens a pull request really changed (on 30 real pull requests;
  [docs/eval/plan.md](docs/eval/plan.md)).
- On 20 real pull requests, it raised 0 false alarms ([docs/eval/v2-check.md](docs/eval/v2-check.md)).

## Working on thennow

```bash
make setup    # a local .venv with everything
make check    # tests, lint and types
```

More: [REQUIREMENTS.md](REQUIREMENTS.md) · [ROADMAP.md](ROADMAP.md) ·
[docs/REUSE.md](docs/REUSE.md) · [examples/hello](examples/hello) (the small app used to
test the GitHub Action)

## Licence

[Apache License 2.0](LICENSE). Copies must keep the [NOTICE](NOTICE) file.

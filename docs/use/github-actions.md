# thennow on GitHub Actions

Every pull request gets one comment with before and after pictures of the screens it
changes. Android apps on GitHub's Linux machines, iOS apps on GitHub's Mac machines.
Nothing to install.

```mermaid
sequenceDiagram
    participant PR as 📝 Pull request
    participant T as 🎬 thennow (GitHub Actions)
    participant C as 🤖 Claude
    participant E as 📱 Emulator or Simulator
    PR->>T: opened or updated
    T->>C: which screens does this change touch?
    C-->>T: the screens, and the taps to reach them
    T->>T: build the app before and after
    T->>E: open each screen on both builds
    E-->>T: pictures and videos
    T->>PR: 💬 one comment
```

## 1. Add the workflow

Save this as `.github/workflows/thennow.yml`:

```yaml
name: thennow
on: pull_request

permissions:
  contents: write        # the videos are pushed to a thennow-media branch
  pull-requests: write   # for the comment

jobs:
  screens:
    runs-on: ubuntu-latest
    timeout-minutes: 60
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0             # thennow compares the pull request with its base
      - uses: msr2604/mobile-thennow@v1
        with:
          claude-token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

thennow builds both versions of the app itself (Gradle, Xcode, Flutter or React Native).

**For an iOS app**, change one line: `runs-on: macos-latest`. The machine decides: Linux
records Android, a Mac records iOS. An app with both can have one job of each.

## 2. The Claude token

Claude reads each change to plan which screens to record and what to tap. It needs a token
from a paid Claude plan (Pro or Max). On your own computer, in the app's folder:

```bash
claude setup-token
```

Copy the token it prints, then save it as a secret:

```bash
pbpaste | tr -d '[:space:]' | gh secret set CLAUDE_CODE_OAUTH_TOKEN
```

> ⚠️ **Use this command, do not paste the token by hand.** The token is long and wraps over
> two lines in the terminal. Pasted by hand, half of it gets lost and Claude answers
> "token is not valid". On Linux use `xclip -o -selection clipboard` in place of `pbpaste`.

Claude can only read the source and choose taps in the app. It cannot run commands.

## 3. Open a pull request

After about 10 to 20 minutes the comment appears. This is what it can say:

| The comment says | It means |
|---|---|
| **N screens changed** | Before and after pictures, with a video folded underneath |
| ✅ **No visible change** | Every screen the pull request reaches was compared and looks the same |
| ✅ **No UI or experience change expected** | The pull request touches no screen (from reading the code). A video shows the app after it |
| ⚠️ **Not everything could be checked** | Something could not be compared. It lists what and why, and never shows a ✅ |
| 🚨 **Unexpected change** | A screen the pull request should not touch looks different |

In the job's log, the line `Claude read the change: ...` tells you the token works. A
yellow warning that starts with "Claude did not read this change" tells you it does not.

Something else? See [Troubleshooting](troubleshooting.md).

## Common changes

**A file that is not in git** (such as `google-services.json`). thennow builds in its own
clean copy of the repository, so put the file there with `setup`:

```yaml
          setup: cp "$GITHUB_WORKSPACE/app/google-services.json" app/
```

**Another JDK:** `java-version: 21`. **Flutter:** add your Flutter setup step before thennow.

**The app is in a subfolder:** `subdir: apps/mobile`.

**iOS: the wrong scheme is built.** Name it: `scheme: MyApp`. **iOS: CocoaPods or a code
generator** runs as `setup`, for example `setup: pod install`.

**You already build the app in CI.** Pass the two APKs and thennow builds nothing. The base
APK is the app as it was where the pull request's branch left the base branch.

```yaml
      - uses: msr2604/mobile-thennow@v1
        with:
          base-apk: base/app-debug.apk
          head-apk: head/app-debug.apk
          claude-token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

## Tokens and pull requests from strangers

A build runs the pull request's code. In the workflow above it runs in the same job as
your tokens. That is fine when only people you trust can push branches. If not, use the
[two-job setup](safe-setup.md): one job builds without secrets, the other records.

Pull requests **from forks** get no secrets from GitHub, so they are recorded without
Claude and without a comment. The report is kept as an artifact.

## What it costs

- **GitHub minutes.** Public repositories: free. Private: your monthly free minutes, then
  about 1 cent a minute on Linux. A Mac minute costs about 10 times more and uses up the
  free minutes 10 times faster.
- **Time.** About 2 minutes to set up, two builds of your app, then about 3 minutes a
  screen. The tiny example app took 8 minutes. The next push to the same pull request is
  faster: its base build and the taps it learned are kept.
- **Claude.** Your Claude plan: one call to read the change, a few for each screen, never
  more than 40 a run.

## All options

| Input | Default | What it does |
|---|---|---|
| `claude-token` | empty | lets Claude read the change and find screens |
| `base-apk`, `head-apk` | empty | Android: APKs built by an earlier step; then nothing is built |
| `setup` | empty | a command that prepares thennow's clean copy for building |
| `build-args` | empty | more build arguments, one per line |
| `java-version` | `17` | Android: the JDK to build with; empty: the job's own `JAVA_HOME` |
| `subdir` | empty | where the app sits, if not at the top |
| `scheme` | guessed | iOS: the Xcode scheme to build |
| `controls` | `2` | screens the pull request should not touch, replayed as an alarm |
| `fail-on-alarm` | `true` | fail the job when one of those screens changed |
| `post` | `true` | post the comment; `false` keeps the report as an artifact only |
| `github-token` | the job's token | reads the pull request, pushes the videos, comments |

The step's output `result` is one of `changed`, `no visible change`, `no screen affected`,
`unexpected change` or `could not verify`. Only `unexpected change` fails the job.

The full report is kept as the `thennow-report-<job>` artifact for 7 days.

## Good to know

- **Without the token** thennow still runs, with less: it reaches only the first screen
  and screens it already knows the way to, and it never says "no UI change".
- **Disk.** GitHub's machine has little free disk. When there are less than 25 GB, thennow
  removes tools a mobile build does not use (CodeQL, Haskell, Swift, .NET, PowerShell,
  Azure's). If a later step of the same job needs one of them, put it in its own job.
- **What the Action installs is locked.** thennow's own packages and Claude Code are
  installed as exact versions, each checked against its checksum.
- **A cancelled job cleans up.** thennow shuts its emulator or simulator down when the job
  is stopped.
- **The videos** live on a `thennow-media` branch of your repository: the last run of
  each pull request.
- **Monorepo.** With `subdir`, a change outside the app's folder is reported as "could not
  check", because the app may use it. Limit the workflow with `paths:` if most pull
  requests do not touch the app.

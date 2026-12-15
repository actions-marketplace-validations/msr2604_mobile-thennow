# thennow on GitHub Actions

Every pull request gets one comment with before and after videos of the screens it
changes. Android, on GitHub's own Linux machines. Nothing to install.

## What the comment shows

- **A screen changed:** two pictures side by side, before and after, with a before/after
  video folded underneath.
- **A screen looks the same:** only a video of the app after the PR.
- **Every screen the PR reaches looks the same:** "✅ No visible change".
- **The PR touches no screen:** "✅ No UI or experience change expected", with a video of
  the app after the PR. This comes from reading the code; nothing is compared.
- **thennow could not check something:** it says so and lists what and why, and never
  shows a ✅. Examples: a screen it could not reach, a screen behind sign-in, more than 5
  screens in one PR, or changed code it cannot read (Java, Objective-C, native code in a
  React Native or Flutter app).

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
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0             # thennow compares the PR with its base
      - uses: msr2604/mobile-thennow@v1
        with:
          claude-token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

thennow builds both versions of the app itself (Gradle, Flutter or React Native).

## 2. Faster: give it the APKs you already build

If your CI already builds the app, pass the two APKs. thennow then builds nothing, so it
needs no JDK, no Flutter and no build flags.

```yaml
      - uses: msr2604/mobile-thennow@v1
        with:
          base-apk: base/app-debug.apk
          head-apk: head/app-debug.apk
          claude-token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

## 3. The AI token

Claude reads each change to plan which screens to record and what to tap, and finds its way
where the plan does not hold. It needs a Claude Code token:

1. On your laptop: `claude setup-token`
2. In the repo: Settings > Secrets and variables > Actions > New secret,
   name `CLAUDE_CODE_OAUTH_TOKEN`.

Claude can only read the source (no commands, no other files) and choose taps in the app.

Without the token thennow still runs, with less: it names screens by walking the code, and
reaches only the first screen and screens it has directions for. It then never says "no UI
change", because nobody read the change.

## What it costs

- Public repos: free.
- Private repos: GitHub's monthly free minutes, then about 1 cent a minute on Linux.
  A run takes about 10 to 20 minutes.

## Options

| Input | Default | What it does |
|---|---|---|
| `base-apk`, `head-apk` | empty | APKs built by an earlier step; then nothing is built |
| `setup` | empty | a command that prepares a fresh copy for building |
| `build-args` | empty | more build arguments, one per line |
| `subdir` | empty | where the app sits, if not at the top |
| `claude-token` | empty | lets the AI find new screens |
| `controls` | `2` | screens the PR should not touch, replayed as an alarm |
| `fail-on-alarm` | `true` | fail the job when one of those screens changed |
| `post` | `true` | post the comment; `false` keeps the report as an artifact only |

The output `result` is one of:

- `changed`: a screen changed (or is new).
- `no visible change`: every screen the PR reaches was compared and looks the same.
- `no screen affected`: the PR touches no screen.
- `unexpected change`: a screen the PR should not touch changed.
- `could not verify`: something could not be checked. The job stays green.
 The full report is always kept as the `thennow-report` artifact.

## Good to know

- Pull requests from forks get a read-only token and no secrets, so they cannot post.
- Your app must work signed out: thennow never signs in.

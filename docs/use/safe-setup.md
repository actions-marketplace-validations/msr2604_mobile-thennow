# A safer setup: build in a job that has no secrets

A build runs the pull request's code, and its build plugins. In the
[simple workflow](github-actions.md) that code runs in the same job as your tokens. thennow starts the build without them, but
code in the same job can still look for them.

If people you do not fully trust can open pull requests, or you want to be careful, build
in one job and record in another. The job that records never runs the app's build:

```yaml
name: thennow
on: pull_request

jobs:
  build:                             # runs the pull request's code: no secrets here
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - name: Build the app before and after
        env:
          BASE: origin/${{ github.base_ref }}
          HEAD: ${{ github.event.pull_request.head.sha }}
        run: |
          export JAVA_HOME="$JAVA_HOME_17_X64"
          git checkout --quiet "$(git merge-base "$BASE" "$HEAD")"
          ./gradlew :app:assembleDebug
          cp app/build/outputs/apk/debug/app-debug.apk "$RUNNER_TEMP/base.apk"
          git checkout --quiet "$HEAD"
          ./gradlew :app:assembleDebug
          cp app/build/outputs/apk/debug/app-debug.apk "$RUNNER_TEMP/head.apk"
      - uses: actions/upload-artifact@v7
        with:
          name: apks
          path: ${{ runner.temp }}/*.apk

  screens:                           # has the tokens: builds nothing
    needs: build
    runs-on: ubuntu-latest
    timeout-minutes: 60
    permissions:
      contents: write
      pull-requests: write
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - uses: actions/download-artifact@v8
        with:
          name: apks
          path: apks
      - uses: msr2604/mobile-thennow@main
        with:
          base-apk: apks/base.apk
          head-apk: apks/head.apk
          claude-token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

**Pull requests from forks** get a read-only token and no secrets from GitHub. thennow
records them without Claude and without a comment, and keeps the report as an artifact.
Do not switch to `pull_request_target` to get around this: that event gives a stranger's
pull request your secrets. thennow refuses to build there.

**A build that needs a token.** thennow hides its own tokens and the machine's from the
build (`GITHUB_TOKEN`, the Claude token, cloud keys). If your build reads a private package
with one of them, pass it in the step's `env` and name it there too:
`THENNOW_BUILD_ENV: GITHUB_TOKEN`.

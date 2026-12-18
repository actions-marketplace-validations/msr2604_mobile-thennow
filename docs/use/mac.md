# thennow on your Mac

No CI? Run thennow on your own Mac before you open a pull request.

## 1. Install

```bash
pipx install mobile-thennow     # or: uv tool install mobile-thennow
thennow setup
```

(Not on PyPI yet: until then, `pipx install git+https://github.com/msr2604/mobile-thennow`.)

`thennow setup` shows what it will install and asks first:

- ffmpeg, the GitHub CLI and a JDK 17 (Homebrew)
- Google's Android tools, the emulator and one Android image (about 1.5 GB)
- one emulator named `thennow`

It skips anything you already have. If you use Android Studio, it uses your SDK and your
emulator. Then check: `thennow doctor`.

## 2. Sign in once

```bash
gh auth login            # to post on your pull requests
claude auth login        # optional: lets the AI find new screens
```

## 3. Use it

```bash
cd my-app
thennow run --pr 123                          # record and comment on PR 123
thennow run --diff main..my-branch --no-post  # just open a local page
```

Already built the APKs? Skip the build:

```bash
thennow run --pr 123 --base-apk base.apk --head-apk head.apk
```

## If it guesses wrong

thennow guesses which part of the app to build. Name it instead:

- `--module :phone`: the Android app module
- `--variant prodDebug`: the Android build variant (for Flutter: the flavor)
- `--scheme MyApp`: the iOS scheme (for Flutter: the flavor)

On a slow machine, `THENNOW_SLOW=2 thennow run ...` doubles every wait.

An Expo app has no android or ios folder until it is made: give
`--setup "npm ci && npx expo prebuild --platform android --no-install"`.

## Good to know

- A pull request from a fork is not built unless you add `--trust-pr`: building runs its
  code on your Mac, as you. Read it first, or pass ready-made APKs.
- thennow starts its own hidden emulator. It never touches a phone on the cable or an
  emulator you have open, and it changes nothing in the emulator it starts from.
- A run takes about 10 to 20 minutes. Builds and directions are cached, so the next run
  of the same app is faster.
- iOS apps work the same way on a Mac with Xcode: `thennow run --pr 123 --platform ios`. It
  uses its own simulator, named "thennow". You do not need an iPhone. The first run builds
  the small helper that taps.

# Changelog

## 1.1.2 (2026-12-19)

- A screen that shows a loading spinner is given up to 20 more seconds to finish loading before thennow calls it "moving". Apps that fetch their first data on launch (Now in Android's For you screen, for example) were reported as "not compared" instead of being compared.

## 1.1.1 (2026-12-19)

No change to how thennow works. The Action is named `mobile-thennow`, so it can be listed on the GitHub Marketplace. Workflows keep using `msr2604/mobile-thennow@v1`.

## 1.1.0 (2026-12-19)

- The GitHub Action records iOS apps too: use `runs-on: macos-latest`. New input `scheme`.
- `examples/hello-ios`: the sample café app for iOS.

## 1.0.2 (2026-12-19)

No change to how thennow works. This release is saved on Zenodo, which gives thennow a DOI for citing it.

## 1.0.1 (2026-12-18)

No change to how thennow works.

- The README's pictures and links now work on the PyPI page too.
- NOTICE says that the GitHub Action downloads Claude Code, which has its own terms.
- Python 3.15 is listed as supported.

## 1.0.0 (2026-12-18)

The first release.

- Finds the screens a pull request touches, in Jetpack Compose, Android Views, SwiftUI,
  UIKit, React Native and Flutter apps. Kotlin, Java, Swift, Objective-C, Dart and
  JavaScript are read, and so are Android resources, storyboards and xib files. Claude
  reads the change too, and the two answers are put together.
- Builds the app before and after, and records each screen on its own hidden Android
  emulator or iOS simulator. The way to a screen is found once and then replayed.
- Compares the pictures. What changes by itself (a clock, a feed) is left out, a change
  must show twice, and screens the change should not touch are replayed as an alarm.
- Writes one comment on the pull request, or a local page. It says "no visible change"
  only for screens it compared, and lists what it could not check.
- Runs as a GitHub Action (Android), or on a Mac (Android and iOS). `thennow verify` lets
  a coding agent check its own work.

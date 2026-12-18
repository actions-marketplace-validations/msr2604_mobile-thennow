# Changelog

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

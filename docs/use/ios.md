# iOS apps

thennow records iOS apps on the iOS Simulator, on your Mac. You do not need an iPhone.
SwiftUI, UIKit, React Native and Flutter apps work.

> On GitHub, use the Action with `runs-on: macos-latest`: see [GitHub Actions](github-actions.md).

## What you need

- A Mac with Xcode, and one iOS simulator runtime (Xcode > Settings > Components)
- thennow installed and signed in: steps 1 to 3 of [thennow on your Mac](mac.md)

`thennow doctor` checks both under "iOS".

## Run it

```bash
cd my-ios-app
thennow run --diff main..my-branch --platform ios --no-post
```

thennow makes its own simulator, named `thennow`, and uses only that one. The first run
also builds a small helper app that does the tapping. That takes a minute or two, once.

If it picks the wrong scheme, name it: `--scheme MyApp`.

## Good to know

- 🔔 **System alerts stay in the picture.** If your app asks for notifications or location
  at launch, the alert is in both recordings. It is the same in both, so it does not cause
  a wrong answer, but it hides part of the screen.
- 🐞 **Flutter shows its DEBUG banner**, in both recordings. The simulator runs debug
  builds only.
- 📦 **Dependencies.** CocoaPods or Swift packages are fetched by the build. If your
  project needs a step first (`pod install`, a code generator), give it with `--setup`.
- 🧱 **Older code works too.** Objective-C classes and categories are read next to Swift,
  and a changed storyboard or xib leads to the screens it lays out. Strings files and
  asset catalogs are not traced to a screen yet: a change there records the app's start.

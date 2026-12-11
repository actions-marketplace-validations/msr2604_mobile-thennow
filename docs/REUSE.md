# What thennow reuses

Checked on 2026-12-10 by reading the code of the journey packages. All are Apache-2.0,
Python 3.12+, `src/` layout, `mypy --strict`. Each NOTICE asks that copies keep the
attribution.

thennow depends on these packages. It does not live inside journey: journey is scoped to
signed-out journey discovery and accessibility checks, and its guard refuses installs and
sign-in, both of which thennow needs.

## Reuse as it is

| Need | Where |
|---|---|
| Screens and navigation paths from source, for Compose, Views, SwiftUI, UIKit, Flutter, React Native | `mobile-screen-graph`: `analyze()` → `SourceMap` of `SourceScreen` and `SourcePath` |
| Changed files between two commits | `mobile_screen_graph.changed_files()` |
| Toolkit plugin contract | `mobile_screen_graph.reader.ToolkitReader`, registered in `registry.READERS` |
| Android UI tree as text | `journey_core.platform.uiautomator.parse()` |
| Pruned screen text for a model | `journey_walker` `explore/prompts.py` `screen_block` |
| Model access through the Claude Code login, no API key | `journey_core.llm` |
| Screenshots | `journey_core.record` |
| Test fakes for device and model | `journey_core.testing` |

## Reuse with changes

| Need | What exists | Change needed |
|---|---|---|
| Changed file → screens | `journey.coverage.affected()` matches only the file that defines a screen | Extend to symbols and shared code. `scan.helper_links` already builds a file-to-identifier index to start from |
| Android device control | `journey_walker` `AndroidDevice`: tap, type, back, launch, snapshots, emulator lock | Add emulator start and stop, app install and uninstall, deep-link launch |
| Reaching a screen with AI | `Explorer` walks journeys from a book | Add a "reach this screen" goal, with no journey book and no workspace |
| Replay without AI | `Replayer` follows a recorded walk, but inside the explorer with model fallback | Lift it out, drop the fallback, save and load scripts |

## Not present, build new

- Deep-link extraction from source (manifest intent filters, URL schemes, linking configs)
- Video recording and image comparison
- Building the target app (Gradle, xcodebuild, Flutter)
- Everything on the iOS device side: simulator control, UI tree, input
- PR handling: base and head checkout, posting, cleanup

## Known gaps in the screen readers

From the per-toolkit READMEs in `mobile-screen-graph`: routes known only at run time,
Flutter `onGenerateRoute`, Beamer and `AutoTabsRouter`, mixed SwiftUI `NavigationPath`,
dialogs on React Native and Flutter. The readers use regular expressions, not a compiler.
The [feasibility test](feasibility/README.md) found the same class of gap: UI that is not a
navigation destination.

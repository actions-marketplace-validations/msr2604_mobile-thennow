# V1 check: every framework, end to end

Run on 2026-12-13 on one Mac (Apple silicon), one emulator or simulator at a time, with
`--no-post`. Two parts: the Phase 0 golden set again, and one real before/after run for each
framework and platform.

## 1. Golden set (no device)

`python eval/run.py` on the 30 pull requests of [phase-0.md](phase-0.md): the same verdicts
as in Phase 0. 17 found, 1 found past the cap, 2 flagged (dependency and translation
changes), 8 quiet, 2 false alarms, 0 missed. At most 5 screens per PR. Slowest PR 11.2 s.

## 2. Device runs

Each app has two test branches, each one commit on top of the app's code: one with a
visible change (it should say "changed") and one with a code-only change (it should say
"no visible change"). Branches live in the local eval copies under `~/.thennow/eval`.

iOS taps wait for journey-walker's iOS driver, so every iOS run records the screen the app
opens on (`thennow path --start`), and the iOS changes were made there.

| Toolkit | Platform | App | Visible change | Result | Code-only change | Result |
|---|---|---|---|---|---|---|
| Compose | Android | Now in Android | Saved empty state | changed, 154 s | comment only | no screens picked (no run needed) |
| Views | Android | Wikipedia | bigger search icon | changed, 482 s | parameter rename | no visible change, 300 s |
| React Native | Android | BlueWallet | bigger About logo | changed, 195 s | rename on Language | no visible change, 195 s |
| Flutter | Android | Lichess | bigger Settings title | changed, 200 s | rename in Settings | no visible change, 196 s |
| React Native | iOS | BlueWallet | red empty-list text | changed, 79 s | rename | no visible change, 72 s |
| Flutter | iOS | Lichess | big red greeting | changed, 132 s | rename | no visible change, 114 s |
| UIKit + SwiftUI | iOS | Wikipedia | red onboarding title | changed, 127 s | `Text(verbatim:)` | no visible change, 117 s |
| SwiftUI | iOS | Ice Cubes | large "Add Account" title | changed, 86 s | local rename | no visible change, 83 s |

Times are whole runs (find, build, device, record, stitch) with builds already cached,
except Wikipedia iOS (head builds of 27 s and 18 s) and the first Ice Cubes run (base build
49 s). Android runs include walking to the screen with saved paths (1 to 7 taps); Wikipedia
Android's 7-step onboarding path is the slowest. Every "changed" result was checked by
looking at the before and after pictures: the only difference is the test change.

All 16 runs give the expected answer.

## Found and fixed during the check

- **Paths with a space were missed.** Git ends such a path with a tab in the diff header,
  and the parser kept the tab, so the finder skipped the file ("not part of the app's
  screens"). Wikipedia iOS keeps onboarding in `App Onboarding/`. Fixed in `gitio`, with a
  test. The golden set gives the same verdicts after the fix.
- **A first screen that loads over the network did not settle in time.** Ice Cubes opens
  an "Add Account" sheet that loads a list of servers with an animated placeholder; it took
  longer than the 6 s settle limit, so both runs were "not compared". The first screen
  after launch now gets 10 s more. The extra time is only used while the screen moves.

## Known limits seen here

- **System alerts stay in the picture.** Lichess and Ice Cubes ask for notification
  permission at launch. `simctl privacy` cannot grant notifications, and closing the alert
  needs a tap, so it shows in both videos. It is the same in both, so it does not cause a
  wrong answer, but it hides part of the screen.
- **Live data.** Ice Cubes' server list comes from the network. It matched in both runs
  here; a list that changes between the two recordings would be a wrong "changed" (V2's
  noise masks are for this).
- **Flutter on iOS shows the DEBUG banner**, the same in both videos (the simulator runs
  only debug builds).
- **iOS covers the opening screen only** until the iOS driver is released.

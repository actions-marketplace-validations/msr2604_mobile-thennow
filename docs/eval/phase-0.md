# Phase 0 results: the screen finder

Run on 2026-12-10 with `python eval/run.py`. Nothing was built or run: the finder only reads
files. Raw results: [phase-0-results.json](phase-0-results.json).

## The test set

30 merged pull requests from three open-source apps, 10 each, picked in the feasibility
study ([docs/feasibility](../feasibility/README.md)):

| App | Toolkit | Platform read |
|---|---|---|
| Now in Android | Kotlin, Compose, Navigation 3 | Android |
| Ice Cubes | SwiftUI | iOS |
| Bluesky (social-app) | React Native | iOS |

The truth for each PR comes from reading its diff and description, not from running the app
([eval/golden.json](../../eval/golden.json)). Where a change shows on many screens (a status
row, a feed skeleton), the truth lists the main ones.

## Results

| Verdict | PRs | Meaning |
|---|---|---|
| found | 17 | a true screen is in the top 5 |
| found past the cap | 1 | a true screen is a candidate, but ranked below 5 |
| flagged | 2 | no app code changed, and the finder says a visible change is still possible |
| quiet | 8 | no visible change, and the finder names nothing |
| false alarm | 2 | no visible change, but the finder names screens |
| missed | 0 | |

- Mean recall (share of the true screens in the top 5, over the 18 PRs with named truth): 0.68.
- Most screens picked for one PR: 5 (the cap).
- Time per PR: median 3.1 s, slowest 13.5 s (Bluesky, about 1,950 files).

### Against the Phase 0 exit rules

| Rule | Status |
|---|---|
| No truly affected screen missed, except the dependency-bump case | Met. 0 missed; the two dependency/translation PRs are flagged. Bluesky #11071 has its truth ranked past 5 (see below). |
| No result lists more than 5 screens | Met. |
| Every screen-file edit is a clean hit | Mostly. 5 of 7 visible screen edits pick exactly one screen. Now in Android #2142 picks all 5 destinations (the change is in the code that builds every destination) and Bluesky #11107 adds 5 tabs next to Messages. |
| Under 30 s per PR | Met. |

## What changed during the phase

The first full run had 2 misses on Ice Cubes. Both were screens that `mobile-screen-graph`
does not list, because the app's router builds them, not another view:

- **#2411**, the Settings tab root (`SettingsTabs`), built by the `AppTab` enum.
- **#2393**, the "add to list" sheet (`ListAddAccountView`), built by a sheet router written as
  a `View` extension.

Fix: a view type that only placing code names (a non-view type, or a function that names 4 or
more view types) is now a screen. Functions are never taken, so Compose `LazyListScope`
helpers and SwiftUI modifiers do not become screens.

Ice Cubes #2510 listed 58 candidates. The changed function was called `suggestions`, and every
`case .suggestions:` of an unrelated enum linked to it. Extension members no longer match on
`case` lines; the PR now lists 3.

## Known limits

- **Logic changes with no visible effect still name screens.** Now in Android #1855 (a renamed
  deprecated API) and Bluesky #12445 (fewer network requests) are false alarms. Reading code
  cannot tell a refactor from a visible change here. The V1 "no visible change" check (R21)
  is meant to catch these after recording.
- **A change inside a large type counts as the whole type.** Ice Cubes #2477 adds a theme to
  a list inside the `Theme` class, so every view that reads `Theme` is a candidate (61). The
  true screen is still ranked first. Reading members of types would narrow this.
- **App-wide helpers fan out.** Bluesky #11071 changes how a handle is printed; 67 screens
  print one, and the screen a person would pick (a profile) is ranked past 5.
- **Not covered yet:** Flutter (no reader), UIKit and Android Views (the readers run, but no test
  app), signed-in screens (out of scope by decision: signed out only).

## Tests

`make check` runs ruff, mypy (strict) and 39 unit tests. The tests write small Compose,
SwiftUI and React Native apps into a temporary folder and check the finder end to end,
including a git repository run through the `thennow screens` command.

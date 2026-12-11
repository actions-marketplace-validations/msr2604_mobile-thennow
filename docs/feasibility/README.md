# Feasibility test: can a code walk find the screens a PR changes?

Run on 2026-12-10. Static only: `git`, `grep` and small throwaway scripts. Nothing was built or run.

## Question

thennow needs to turn a PR diff into a list of screens to record. The planned method is a
static walk: start at the changed code, follow "who uses this" upward until a screen
definition is reached. This test measures how well that works on real merged PRs.

## Sample

30 merged PRs, 10 per app, picked to mix screen-file edits, shared components, non-UI
logic and no-visual changes.

| App | Toolkit | Screens | Raw report |
|---|---|---|---|
| [Now in Android](https://github.com/android/nowinandroid) | Compose | 5 + 1 dialog | [raw/nowinandroid.md](raw/nowinandroid.md) |
| [Ice Cubes](https://github.com/Dimillian/IceCubesApp) | SwiftUI | ~111 entries | [raw/icecubes.md](raw/icecubes.md) |
| [Bluesky](https://github.com/bluesky-social/social-app) | React Native | 82 | [raw/social-app.md](raw/social-app.md) |

Each raw report has the per-PR table, the chain walked, and what a reader for that toolkit
needs. The scripts used are in [probes/](probes/); they are probes, not product code.

## Result

| Verdict | Now in Android | Ice Cubes | Bluesky | Total |
|---|---|---|---|---|
| Hit (right screens) | 2 | 6 | 4 | **12** |
| Over-broad (right screens plus extras) | 2 | 3 | 4 | **9** |
| Miss | 0 | 1 | 0 | **1** |
| False alarm (no visible change, screens reported) | 4 | 0 | 0 | **4** |
| Correctly "no visual impact" | 2 | 0 | 2 | **4** |

Two of the Bluesky over-broad results are also PRs with no visible change. Extra PRs
outside the main 30 added 2 hits and 2 misses (a settings dialog and the post composer).

## What this means

1. **The walk rarely loses the true screen.** One miss in 30, and that was a dependency
   bump with no app source to walk. Recall is good enough to build on.
2. **It is precise only for screen-file edits.** 6 of 6 visible screen-file edits were clean
   one-hop hits. For shared components and logic it returns a large share of the app:
   52 of 82 screens for a handle formatter, all 111 for a theme type.
3. **It cannot tell "runs this code" from "looks different".** A test tag, an API rename and
   a dead-branch removal all got screens reported. Only running both builds and comparing
   pixels can answer that.
4. **Reaching the screen is harder than finding it.** Now in Android has one deep link. Ice
   Cubes has one, and it needs login. Bluesky has URL routes for 80 of 82 screens, but on
   native every one is behind login. Many changes also show only in a certain state: RTL
   locale, offline, a post with a poll, the second page of a list.
5. **Not all UI is a navigation screen.** Dialogs, the composer, drawers, bottom bars and
   the logged-out flow hang off the app shell. A strict screen-marker walk returns nothing
   for them.
6. **File-level walking is useless.** On Bluesky one component reaches 1,354 of 2,005 files.
   The walk must track symbols, resolve platform files (`.ios`, `.web`) per platform, and
   run at the PR's own commit.
7. **Speed is not a problem.** Indexing took 0.1–1.6 s and each walk under 5 s.

## Design changes that follow

These are carried into [REQUIREMENTS.md](../../REQUIREMENTS.md).

- The walk is a **candidate finder**, not the judge. It sorts each PR into a class (direct,
  shared, shell, no source change, none) and the recording shows what really changed.
- Shared code is **ranked and capped**, never listed in full.
- A cheap before/after frame comparison is needed from the first version, so a recorded
  journey can say "no visible change" instead of showing two identical videos.
- Screens behind sign-in cannot be reached without an account. The decision taken after
  this test: thennow records signed-out screens only and lists the rest as "needs sign-in".
- App shell, dialogs and sheets are first-class targets next to navigation screens.

## Limits of this test

- 30 PRs is a small sample, and the categories were chosen by hand.
- Ground truth came from PR text and diffs. No screenshots were opened and no app was run.
- Ice Cubes and Bluesky were walked at current `main`, not at each PR's commit. This
  inflated at least one Bluesky result (46 screens, 3 at the PR's own commit).
- All PRs were small (under 40 files).
- Four claims were re-checked by hand against GitHub and the clones and held:
  Now in Android #2089, #1855 and #1673, and Ice Cubes #2501.

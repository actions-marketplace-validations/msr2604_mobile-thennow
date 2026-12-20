# How well thennow works

Everything here comes from real, merged pull requests of open-source apps. You can run
the first part yourself: `python eval/run.py --read`.

## 1. Does it find the right screens?

60 pull requests, 10 for each of six apps. For each one, the screens a user would see
change were written down first, from reading the change with an AI assistant's help
([eval/golden.json](../eval/golden.json)). Then thennow was asked. Nothing is built or run
for this test, so the answer key itself can be wrong in places.

| App | Built with | Changes scored | Found by the code walk | With Claude too |
|---|---|:---:|:---:|:---:|
| Now in Android | Jetpack Compose | 2 | 100% | 100% |
| Ice Cubes | SwiftUI | 10 | 57% | 81% |
| Bluesky | React Native | 6 | 76% | 76% |
| wger | Flutter | 5 | 80% | 90% |
| Wikipedia | Android Views | 5 | 71% | 81% |
| Kickstarter | UIKit | 5 | 60% | 90% |

How to read it: a pull request often changes several screens. For each pull request we
take the share of its screens that thennow put among the 5 it records, then average that
over the pull requests in the row. A screen it found but ranked 6th counts as not found.
"Changes scored" are the pull requests with a visible change on named screens. In the
three newer apps, whose answer key was written before thennow ran, the average is 70% for
the code walk and 87% with Claude. The other pull requests have no screen to name: they change nothing a user
can see, or they change the frame around every screen.

What else the test shows:

- 🎯 **With Claude, every one of the 18 visible changes in the three newer apps was
  caught**: for each, at least one right screen was among the 5 (for the 3 that change
  the frame around every screen, the frame). The code walk alone missed one and ranked
  one too low.
- 🔇 **Pull requests with nothing to see** (tests, CI, docs): thennow named no screen, for
  all 6 in the three newer apps.
- 🔁 **Pull requests that change behaviour but not looks:** thennow names the screens that
  use the changed code, records them, and then reports "no visible change". That costs
  time, not correctness.
- 🧩 **Where it misses:** shared code that many screens use, where only 5 fit, and a view
  that sits inside a screen but is built far away from it.
- 🧱 **Not measured here:** apps written mostly in Java or Objective-C, or laid out with
  storyboards. thennow reads those since 2026-12-18, but so far they are only covered by
  its own tests, not by real pull requests.

The first three rows were scored on 2026-12-15, the last three on 2026-12-18. The truth for
the last three was written before thennow was run on them, and not changed after.

## 2. Does it record and compare correctly?

One real run for each toolkit and platform, on a Mac, with a deliberate change (it should
say "changed") and a rename that changes nothing (it should say "no visible change").

| Built with | Platform | App | Visible change | Rename only |
|---|---|---|:---:|:---:|
| Compose | Android | Now in Android | ✅ changed | ✅ no screen picked |
| Views | Android | Wikipedia | ✅ changed | ✅ no visible change |
| React Native | Android | BlueWallet | ✅ changed | ✅ no visible change |
| Flutter | Android | Lichess | ✅ changed | ✅ no visible change |
| React Native | iOS | BlueWallet | ✅ changed | ✅ no visible change |
| Flutter | iOS | Lichess | ✅ changed | ✅ no visible change |
| UIKit and SwiftUI | iOS | Wikipedia | ✅ changed | ✅ no visible change |
| SwiftUI | iOS | Ice Cubes | ✅ changed | ✅ no visible change |

16 of 16 gave the expected answer (2026-12-18). A warm run took 2 to 19 minutes.

This table was first measured on 2026-12-13, and measured again after the comparison was
made stricter (part 4). The second time did not pass at once. The first try found three
bugs and one thing an emulator does by itself, all fixed before the runs were repeated:

- the iOS recorder asked for the app before it was installed, so no iOS run started
- a blinking text cursor counted as a change
- a search for a screen went on from the home screen after the app had closed
- an emulator with the Play Store updates its WebView soon after it starts, which closes
  every app that uses one. thennow now records once more when the app leaves the screen

## 3. Does it raise false alarms?

20 more merged pull requests (Lichess, Wikipedia, BlueWallet, Now in Android) were run
whole on an Android emulator: 53 screens compared, **0 false alarms** (2026-12-18).

Two honest notes about that number:

- None of those 20 pull requests had a visible change on a screen that can be reached
  signed out. So this test shows thennow does not cry wolf. Part 5 tests whether it
  catches changes.
- 43 more screens were not compared, and were reported as "could not check", not as "the
  same": 15 need an account, 18 could not be reached signed out, and 10 kept changing by
  themselves (a chess board with a new puzzle each time, a web page still loading).

The same 20 were first run on 2026-12-14, with 41 screens compared and 0 false alarms.

## 4. The stricter comparison

On 2026-12-18 the comparison was made stricter: it now also sees small things (a badge)
and whole areas that shift colour a little (a background a shade darker), and it checks
that the app is really the thing on screen. Parts 2 and 3 were both measured again after
that, and the numbers above are the new ones.

## 5. Does it miss real changes?

Parts 2 and 3 cannot answer this: part 2 has one hand-made change per toolkit, and part 3
had no visible change to find. So we made 32 small changes on purpose and checked how many
thennow reports. The plan, and how each outcome is scored, was written down before the first
run ([eval/seeded/DESIGN.md](../eval/seeded/DESIGN.md)).

Four Android apps, two screens each that can be reached signed out, and four kinds of change
on each screen: a **colour**, a **size** (about 8 dp), a **text**, and an element **removed**.
Each change is one small commit on a recent main of the app
([eval/seeded/mutants.json](../eval/seeded/mutants.json)). One thennow run for each, with no
repeats (2026-12-20, thennow 1.1.1).

| App | Built with | Caught | Missed | Not checked |
|---|---|:---:|:---:|:---:|
| Now in Android | Compose | 7 | 0 | 1 |
| Wikipedia | Views | 8 | 0 | 0 |
| BlueWallet | React Native | 8 | 0 | 0 |
| Lichess | Flutter | 8 | 0 | 0 |
| **All** | | **31** | **0** | **1** |

- ✅ **Every change it compared, it caught: 31 of 31.** Counting the one it could not check,
  it reported 31 of 32 (97%). No kind was missed: colour, size, text and removed were each
  caught every time thennow compared them.
- 🔎 **The changes it marked were the right ones.** For every caught change we looked at
  where thennow drew its boxes: on the seeded element (a red button, a new label, things
  below a bigger spacer moving down), not on live content.
- ⏳ **The one it could not check** was Now in Android's first screen: the app shows a
  loading wheel for about 16 seconds on a fresh install, and thennow gave up waiting just
  before it went. thennow said "the screen kept moving", not "the same". Version 1.1.2 waits
  longer while a loading sign is on screen. The 8 Now in Android changes were run again on
  1.1.2: **8 of 8 caught** ([results-1.1.2-nia.tsv](../eval/seeded/results-1.1.2-nia.tsv)).
- 🚨 **One false alarm, on a screen that was not seeded:** Wikipedia's article screen,
  because the home feed showed a different article on the second build.
- 🔁 **One catch came a different way.** Renaming "Search Wikipedia" also broke the tap that
  reaches the search screen, so thennow reported that screen changed because the path no
  longer worked. The new wording is visible, boxed, on the screen next to it.

Two things did not go as planned, and are reported here, not hidden. One run (BlueWallet,
colour on the About screen) stopped after both builds with no report, so it was run once
more, unchanged. And the plan said to reuse each app's base build; in fact each run built
base itself (from cache), which only costs time.

Every outcome is in [results-1.1.1.tsv](../eval/seeded/results-1.1.1.tsv). A run took about
6 minutes (3 to 28), 4.5 hours for all 32.

How far this goes: these changes are small but clear, on screens thennow can reach, in apps
it was developed on. It says thennow sees such a change when it gets to the screen. It does
not say how it does on changes smaller than these, on screens behind a login, or on iOS.

## What we do not know yet

- How often it is right on your app. Six apps are not many.
- How it does on screens behind a login. It does not go there.
- Whether the stricter comparison raises false alarms on apps with subtle animations.
  It raised none on these four apps.

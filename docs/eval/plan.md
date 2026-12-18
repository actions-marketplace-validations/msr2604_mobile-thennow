# Claude plans: scored on 30 real pull requests

2026-12-15. `python eval/run.py --read`, on the same 30 merged pull requests as
[phase 0](phase-0.md): Now in Android (Compose), Ice Cubes (SwiftUI), Bluesky (React Native).
Claude (Sonnet 5.5) gets the diff and may read the source; one call a change. Nothing is built
or run. Every answer is in [plan-results.json](plan-results.json).

| | Finder alone | Claude alone | Both, as a run uses them |
|---|---|---|---|
| Truly affected screens named (mean over 18 changes) | 0.68 | 0.72 | **0.81** |
| Screens listed, all changes | 59 | 32 | 64 |
| Time a change | 1 to 12 s | 3 to 50 s more (median 11 s) | |

- Claude named no screen on 2 changes a user would see: Now in Android #1957 and Bluesky #11071.
  The finder flagged both. This is why "no UI change" needs both readings.
- Both name screens on Bluesky #12445, which changes nothing visible. The recording decides.
- On Now in Android #1855 only the finder flags the app shell; Claude says no change.
- The screens were judged from reading each change, not from running the apps, and where a
  change shows on many screens the list holds the main ones only.
- Claude's answer varies between runs. On an earlier try with a slightly different question it did
  name Bluesky #11071's screen.
- One rule was changed after this run: when Claude names no screen, the finder's screens with
  no room in the run count as missed (they block "no change") instead of being noted.

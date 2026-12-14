# V2 check: false alarms on 20 real pull requests

Run on 2026-12-13 and 14 on one Mac (Apple silicon), one Android emulator, with
`--no-post`. The V2 exit test is "fewer than 1 false alarm in 20 PRs".

## The pull requests

20 merged PRs, the most recent small ones (up to 8 files, no dependency bumps or
translations), from four apps:

| App | Toolkit | PRs |
|---|---|---|
| Lichess | Flutter | 4181, 4156, 4132, 4122, 4118, 4113, 4087, 4081, 4064 |
| Wikipedia | Views | 7264, 7260, 7254, 7251, 7245, 7241 |
| BlueWallet | React Native | 9176, 9173, 9153 |
| Now in Android | Compose | 2089, 2018 |

Each ran as `thennow run --pr N --platform android`: the screens the finder picks, plus up
to 2 control screens (screens with a saved path that the finder says the PR does not
reach). A false alarm is a "changed" or "unexpected change" on a screen that did not
really change.

## Result

**0 false alarms** in the final run of all 20 PRs.

- 41 screens compared: 16 picked by the finder, 25 controls. All "no visible change".
- 33 screens not reached signed out, 15 need an account (Lichess and BlueWallet accounts,
  wallets, Wikipedia login). These are not recorded, so they cannot raise an alarm.
- 2 Now in Android PRs touch no screen (a test tag, `Enum.entries`): nothing to record.
- No PR in this set has a visible change on a screen reachable signed out, so this checks
  false alarms only. That changes are found is checked separately: the six V2 runs on test
  branches, and one more run after the last fix (Lichess Settings title: "changed", one
  box, both controls unchanged).
- A run that records takes 8 to 33 minutes, mostly builds and model calls to find new
  screens.

## False alarms found on the way, and fixed

The first runs gave 2 false alarms. Both were fixed, and those PRs were run again:

1. **Wikipedia 7260, at midnight.** The run crossed midnight, so the "featured article of
   the day" changed between base and head. Both base recordings were made before
   midnight, so the noise mask missed it. Fix: base is recorded the second time after
   head (base, head, base), so content that changes during the run differs between the
   two base recordings too.
2. **Lichess 4156, the engine arrow.** On the analysis board the engine's suggested move
   (d4 or e4) varies between runs. Both base recordings happened to agree. Fix: when a
   step differs, base and head are each recorded once more; a change must show again, and
   what differs between recordings of the same build is left out. This costs two more
   recordings, only for screens that look changed.

Because these fixes were made on the same 20 PRs, the 0 should be confirmed on PRs not
used here.

## Other problems the run found, and fixed

- `--pr` on a shallow clone: the commit before a merge commit could be missing, and
  thennow's copy of the source did not fetch a commit that is on no branch. Both fixed.
- A Flutter build on top of another commit's build files failed (a plugin changed
  version). A failed build is now tried once more after `flutter clean`.
- The explorer created a wallet in BlueWallet to reach the Receive screen. Its rules now
  say never to create, add, import or restore a wallet, profile or anything that holds
  keys, money or personal data; such a screen counts as needing an account. The saved
  path was deleted; the re-run stopped at "needs sign-in".
- Some Lichess PRs pin Flutter 3.50.1; it was installed in `~/.thennow/flutter`.

## Left for later

- **Reaching screens.** Most "could not reach" come from the run's model budget running
  out, from Lichess answering the emulator with a Cloudflare challenge (puzzles, streaks,
  broadcasts), and from Wikipedia giving a card's label with `<i>` markup, which the tap
  then cannot find.
- **Controls only come from saved paths.** A new app has none until screens are found, and
  a PR whose finder picks nothing records nothing, so no control runs either.

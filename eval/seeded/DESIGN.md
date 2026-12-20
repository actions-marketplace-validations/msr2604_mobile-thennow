# Seeded-change study (RQ4: how often does thennow miss a real visual change?)

Fixed before any run, 2026-12-20. Mutants are listed in `mutants.tsv` before they run; none are dropped after.

## Setup
- Android only, on the Mac mini, emulator AVD `thennow` (own copy; Medium_Phone and talkover-check untouched).
- thennow from main (30bbc01, = 1.1.1 code + docs). Model default (claude-sonnet-5-5) via the Claude Code CLI login.
- 4 apps, one per Android toolkit, all used in RQ2/RQ3: Now in Android (Compose), Wikipedia (Views), BlueWallet (React Native), Lichess (Flutter).
- Base = a recent main commit of each app. Each mutant = one small commit on top of base.
- Run: `thennow run --diff BASE..MUTANT --no-post --json out.json --base-apk <base build>`; one run per mutant, no repeats.

## Mutants
Per app: 2 screens reachable signed out. Per screen: 4 kinds, one edit each, to one element the user can see on first view of that screen:
1. colour: change a text or background colour to a clearly different one
2. size: change one element's size or padding by a small amount (about 8 dp / 8 px)
3. text: change one visible label
4. remove: stop drawing one element
4 apps x 2 screens x 4 kinds = 32 mutants.

## Outcome per mutant (from the JSON report, the seeded screen only)
- caught: seeded screen reported "changed"
- missed: seeded screen reported "no visible change" (a real miss)
- not picked: seeded screen not among the screens thennow chose
- not checked: picked, but could not reach / not compared / needs sign-in
Also record: any other screen reported "changed" (false alarm unless it really shows the change), run time.

## Reported numbers
- detection rate = caught / (caught + missed): how often a compared change is seen
- end-to-end rate = caught / all 32: how often a change is reported at all
- breakdown by kind and by app; every mutant listed with its outcome.

## Validity check (added 2026-12-20, before any result was seen)
For every "missed", look at thennow's head screenshot of that screen by eye. If the seeded change is not on screen there (for example, code chose another text, or the element sits below the fold), the mutant is reported as "invalid" in its own column, with the reason. It is not counted as caught or missed, and it is not removed from the list.

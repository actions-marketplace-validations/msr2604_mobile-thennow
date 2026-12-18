---
name: thennow
description: Record before and after videos of the mobile screens your change touches, and attach them to the pull request as proof. Use after changing UI code in an Android or iOS app (Compose, Views, SwiftUI, UIKit, React Native, Flutter), before saying a UI change works.
---

# Proof of a UI change with thennow

`thennow verify` builds the app twice (where your branch left the default branch, and the
checkout as it is now, uncommitted work included), plays the screens your change reaches on
a headless emulator or simulator, and compares them. It posts one comment on the branch's
open pull request, or writes a local page when there is none.

## When

- After a change to code that draws a screen, and before you say the change works.
- Not for changes with no UI (tests, build files, docs): it would say "no screen affected".
- Run `thennow doctor` once first if this machine has not run thennow before.

## How

1. Open the pull request first if you want the proof posted on it (`gh pr create`).
   Otherwise thennow writes a local page.
2. Start it in the background. A run takes 5 to 30 minutes, mostly builds:

   ```bash
   thennow verify --platform android --json thennow-result.json
   ```

   Add `--build-arg=ARG` for build settings the app needs (a Flutter `--dart-define`, a
   Gradle `-P` property), and `--setup "COMMAND"` for the project's own setup step.
3. When it ends, read `thennow-result.json`. `result` is one of:

| result | exit | what to tell the user |
|---|---|---|
| `changed` | 0 | The screens changed; link the comment or page. Check the before and after pictures show what you meant to change. |
| `no visible change` | 0 | Every screen your change reaches was compared and looks the same. If you meant a visible change, it did not show. |
| `no screen affected` | 0 | The change reaches no screen (from reading the code; nothing is compared). The changed app's start is recorded. |
| `unexpected change` | 3 | A screen your change should not touch changed. Look at it before anything else: fix it, or explain why it changed. |
| `could not verify` | 4 | Something your change reaches could not be checked: a screen not reached or behind sign-in, more than 5 screens, or code thennow cannot read. Say so plainly; list each screen's `detail` and the `skipped` reasons. |

Exit code 2 is an error before recording (setup, build); its message says what to fix.

With the thennow MCP server, `verify_start` and `verify_status` do steps 2 and 3: start,
then ask for the status every few minutes until it is `done` or `failed`. The server
records only the folder it was started for, and writes a local page unless you pass
`post: true`. From a shell,
`thennow start` and `thennow status` do the same.

## Rules

- Never claim more than the result shows. "Could not verify" is not "works".
- Never sign in to the app, and never create accounts, wallets or profiles to reach a
  screen. Screens behind an account are reported as "needs sign-in"; leave them.
- One run at a time per machine: runs share the emulator.
- Do not delete what thennow keeps in `~/.thennow` (saved paths make the next run faster).

# For coding agents

A coding agent such as Claude Code can check its own UI work before it says "done".
`thennow verify` compares the folder as it is now, uncommitted work included, with where
the branch started.

```mermaid
flowchart LR
    A["🤖 Agent changes<br>UI code"] --> B["thennow verify"]
    B --> C{"result"}
    C -->|changed| D["✅ Shows the pictures<br>as proof"]
    C -->|no visible change| E["🤔 The change<br>did not show"]
    C -->|unexpected change| F["🚨 Fix what<br>it broke"]
    C -->|could not verify| G["⚠️ Says so plainly"]
```

## The commands

```bash
thennow verify --json result.json   # run now, and wait (10 to 20 minutes)
thennow start                       # the same, in the background
thennow status                      # is it done? what did it find?
```

`verify` posts on the branch's open pull request when there is one. Otherwise it writes a
local page. Add `--no-post` to always get the page.

| `result` | Exit code | Meaning |
|---|---|---|
| `changed` | 0 | screens changed; the pictures show how |
| `no visible change` | 0 | every screen the change reaches looks the same |
| `no screen affected` | 0 | the change reaches no screen |
| `unexpected change` | 3 | a screen the change should not touch looks different |
| `could not verify` | 4 | something could not be checked; the summary lists what |

Exit code 2 is an error before recording, such as a failed build. Its message says what to fix.

## Teach your agent

Copy [skills/thennow](../../skills/thennow/SKILL.md) into your agent's skills folder (for
Claude Code: `~/.claude/skills/thennow/`). It tells the agent when to run thennow, how to
read the result, and what it must never claim.

## On every push

```bash
thennow hook install     # start a background check on every git push
thennow hook remove
```

The hook never blocks or fails a push.

## Faster checks

`thennow watch` keeps the "before" build ready while you work, so each check builds only
your change. Stop it with Ctrl-C. `thennow prepare` does the same once.

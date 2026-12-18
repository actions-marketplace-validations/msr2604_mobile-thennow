# 🛡️ Security

thennow builds and runs the app of a pull request, so it runs code written by whoever
wrote the change. What it does about that:

- Builds get no GitHub, Claude or cloud tokens, and run in thennow's own copy of the
  repository.
- Claude gets read-only tools, kept to the source folder, and can only answer with screen
  names and words to tap.
- It starts its own emulator or simulator, and never signs in to the app.
- On GitHub, see the [two-job setup](docs/use/safe-setup.md) for pull requests from people
  you do not fully trust.

## 📮 Report a problem

Report privately on GitHub: the **Security** tab, then **Report a vulnerability**.
Please do not open a public issue.

Say what you ran, what happened, and what you expected. For example:

| Kind | Example |
|---|---|
| a leak | a token in a log, a comment or a report |
| a file outside the folder | it reads or writes outside the repository's copy |
| a command | a crafted pull request makes it run a command outside the build |
| a wrong claim | a way to make it say "no visible change" for a screen that changed |

You get an answer within a week. Reporters are credited unless they prefer not to be.

## 📦 Supported versions

Only the latest release.

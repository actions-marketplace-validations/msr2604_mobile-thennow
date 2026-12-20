# thennow 🎬

[![PyPI](https://img.shields.io/pypi/v/mobile-thennow)](https://pypi.org/project/mobile-thennow/) [![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25437602.svg)](https://doi.org/10.5281/zenodo.25437602) [![Paper](https://img.shields.io/badge/paper-10.5281%2Fzenodo.25440419-blue)](https://doi.org/10.5281/zenodo.25440419)

**See what a pull request changes in your mobile app, before you merge it.**

thennow finds the screens a pull request touches, records each one before and after on an
emulator, and posts the result as one comment on the pull request.

<p align="center">
  <img src="https://raw.githubusercontent.com/msr2604/mobile-thennow/main/docs/images/demo.gif" width="420" alt="A small café app, before and after a pull request: on the order screen the Place order button turned green and got bigger">
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/msr2604/mobile-thennow/main/docs/images/pr-comment.png" width="520" alt="thennow's comment on the pull request: 1 screen changed, with a before and an after picture">
</p>

<p align="center"><sub>A real run on the <a href="https://github.com/msr2604/mobile-thennow/tree/main/examples/hello">example app</a> in this repository.
The change made the "Place order" button green and bigger. thennow found the order screen,
tapped its way there on both versions, and wrote this comment.</sub></p>

## 🚀 Try it

**1.** Add this file to your Android app's repository as `.github/workflows/thennow.yml`:

```yaml
name: thennow
on: pull_request
permissions:
  contents: write        # the videos go to a thennow-media branch
  pull-requests: write   # for the comment
jobs:
  screens:
    runs-on: ubuntu-latest
    timeout-minutes: 60
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - uses: msr2604/mobile-thennow@v1
        with:
          claude-token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

**2.** Save a Claude token as a secret (needs a paid Claude plan):

```bash
claude setup-token        # copy the token it prints
pbpaste | tr -d '[:space:]' | gh secret set CLAUDE_CODE_OAUTH_TOKEN
```

**3.** Open a pull request. The comment arrives in about 10 to 20 minutes.

More options, and what each result means: [thennow on GitHub Actions](https://github.com/msr2604/mobile-thennow/blob/main/docs/use/github-actions.md).
No CI, or an iOS app? [Run it on your Mac](https://github.com/msr2604/mobile-thennow/blob/main/docs/use/mac.md).

## 🧭 How it works

📝 Pull request → 🔎 find the screens it touches → 🔨 build the app before and after →
📱 record each screen on both builds → 🖼️ compare the pictures → 💬 one comment

thennow reads the code change to find the screens, and Claude reads it too. It then starts
its own hidden emulator, taps its way to each screen, and compares what it sees.
[How it works, step by step](https://github.com/msr2604/mobile-thennow/blob/main/docs/how-it-works.md).

## 📱 Works with

| Your app is built with | Android | iOS |
|---|:---:|:---:|
| Jetpack Compose | ✅ | |
| Android Views (XML) | ✅ | |
| SwiftUI | | ✅ |
| UIKit | | ✅ |
| React Native | ✅ | ✅ |
| Flutter | ✅ | ✅ |

On GitHub Actions and on a Mac: Android and iOS (iOS on a simulator, no iPhone needed).

## 💡 Good to know

- 🙈 **It does not guess.** It says "no visible change" only for screens it really compared.
  Anything it could not check is listed, with the reason.
- 🔓 **Signed-out screens only.** thennow never signs in to your app.
- 🖐️ **Up to 5 screens** per pull request. More are named, not recorded.
- 🛟 **Your devices are safe.** It starts its own emulator and never touches a phone on a
  cable or an emulator you have open.
- 🤖 **It uses your Claude plan**, never an API key: at most 40 calls a run.

## 📊 How well does it work?

The numbers, from real pull requests of open-source apps, are in [results](https://github.com/msr2604/mobile-thennow/blob/main/docs/results.md).

> **Status: version 1, and early.** It works end to end on the apps it was tried on.
> Tell us where it is wrong: [open an issue](https://github.com/msr2604/mobile-thennow/issues).

## 📚 Docs

| I want to... | Read |
|---|---|
| set it up on GitHub | [GitHub Actions](https://github.com/msr2604/mobile-thennow/blob/main/docs/use/github-actions.md) |
| run it on my Mac | [Mac](https://github.com/msr2604/mobile-thennow/blob/main/docs/use/mac.md) · [iOS](https://github.com/msr2604/mobile-thennow/blob/main/docs/use/ios.md) |
| let a coding agent check its own work | [Agents](https://github.com/msr2604/mobile-thennow/blob/main/docs/use/agents.md) |
| fix something that went wrong | [Troubleshooting](https://github.com/msr2604/mobile-thennow/blob/main/docs/use/troubleshooting.md) |
| understand or change the code | [How it works](https://github.com/msr2604/mobile-thennow/blob/main/docs/how-it-works.md) · [Contributing](https://github.com/msr2604/mobile-thennow/blob/main/CONTRIBUTING.md) |

## 📄 Paper

A tool paper describes the design and the evaluation: [thennow: Diff-Driven Before-and-After Screen Recording for Reviewing Mobile Pull Requests](https://doi.org/10.5281/zenodo.25440419) (preprint, December 2026). To cite the software or the paper, use [CITATION.cff](https://github.com/msr2604/mobile-thennow/blob/main/CITATION.cff) or GitHub's "Cite this repository" button.

## Licence

[Apache License 2.0](https://github.com/msr2604/mobile-thennow/blob/main/LICENSE). Copies must keep the [NOTICE](https://github.com/msr2604/mobile-thennow/blob/main/NOTICE) file.

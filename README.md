# thennow

Before and after videos of the mobile screens a pull request changes.

thennow reads a PR's diff, finds the screens it touches, records the same journey on the
base build and the PR build, and posts both side by side on the PR. It runs on your own
machine with a headless emulator or simulator.

**Status:** planning. No code yet. V1 records signed-out screens only.

- [REQUIREMENTS.md](REQUIREMENTS.md): what it must do
- [ROADMAP.md](ROADMAP.md): versions and build order
- [docs/feasibility/](docs/feasibility/README.md): test of the core idea on 30 real PRs
- [docs/REUSE.md](docs/REUSE.md): what it reuses from the journey packages

## Licence

[Apache License 2.0](LICENSE). Copies must keep the [NOTICE](NOTICE) file.

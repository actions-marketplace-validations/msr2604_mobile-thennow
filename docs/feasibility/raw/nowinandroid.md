# Screen-finder feasibility: Now in Android (android/nowinandroid)

Run date 2026-12-10. Static only: git + grep + reading files. Nothing built or executed.
Clone: `evalapps/nowinandroid` (main @ 2982e63c, 2026-10-20).
Old-commit worktree (sparse, .kt/.kts only, 2 MB): `evalapps/nowinandroid-old`.

Legend: **[checked]** = I read the code/diff or ran the grep. **[inferred]** = my reasoning, not verified by running the app.

## Sampling notes (read first)

- The last 18 months (since 2025-06-10) have ~63 merged PRs, and by title almost all are Gradle/CI/docs/dependency work [inferred from titles]. Only 3 small PRs in that window visibly change UI (#2142, #1957, #1886); the two Nav3 migrations (#2003, #1902) are 170+ files and were skipped.
- To get the requested mix I went outside the window for 2 of the 10: **#1855 (2025-04, ~20 months)** and **#1673 (2024-10, ~26 months)**.
- 6 of the 10 PRs turned out to have **no visible change** even though 4 of them edit UI or UI-feeding code. That is what this repo's history looks like; I did not hide it. To add signal I ran 3 extra PRs (separate table, not in headline totals).
- The app changed navigation library mid-window (Navigation-Compose typed routes -> Navigation 3 on 2025-12-03), so walks were done at each PR's merge commit, covering both marker styles.

Verdict scale: HIT / PARTIAL / MISS / OVER-BROAD for PRs with a visible change. For PRs with no visible change: NONE-OK (rule says "no visual impact") or FALSE-POSITIVE (walk names screens anyway).

Walk rules used (what a script could do): symbol = changed top-level function/class; references = word-boundary grep over `src/main` .kt files, excluding test source sets and `@Preview` functions; stop at a destination marker (`composable<T>`, `composable(route=`, `entry<T>`). Added rule, because the literal method fails without it: **if the walk reaches the composable that hosts `NavHost`/`NavDisplay`, the theme, or the Activity without passing a destination, report "APP SHELL = all destinations"**.

## Main table (10 PRs)

| PR | Title | Category | Ground-truth screens | Walk result | Verdict | Hops | Judgement a script lacks | Reachability of affected screen |
|---|---|---|---|---|---|---|---|---|
| [#2142](https://github.com/android/nowinandroid/pull/2142) (2026-10) | Integrate Navigation 3 deep linking | Screen file (ForYouScreen/VM) + nav core, 21 files | **ForYou, only when launched from a deep link** (linked news item opens in a Custom Tab, top bar stays). Normal launch: no change [inferred from diff] | File-level: ForYou + Bookmarks, Interests, Topic, Search (Navigator.kt / NavigationState.kt are a parameter of every `xEntry(navigator)`; NiaApp.kt hosts NavDisplay). Symbol-level (`goBack`, `isAtTopLevel`): ForYou + Topic + Search + shell [checked] | **OVER-BROAD** (1 right + 4 extra; +2 extra at symbol level) | ForYouScreen -> `entry<ForYouNavKey>`: 1. Navigator -> 5 entry providers: 1 | Knowing the nav-core edits are behaviour-preserving for non-deep-link launches; knowing the effect needs a deep-link launch | Deep link exists: `https://www.nowinandroid.apps.samples.google.com/foryou/{linkedNewsResourceId}` [checked in MainActivity + manifest]. Needs a real news id (demo flavor: ids in `core/network/src/main/assets/news.json`). No login |
| [#2089](https://github.com/android/nowinandroid/pull/2089) (2026-03) | fix: use correct test tag in BookmarksScreen LoadingState | Screen file | **None visible** (only a `testTag` string) [checked] | Bookmarks: `LoadingState` -> `BookmarksScreen` (state overload) -> `BookmarksScreen` -> `entry<BookmarksNavKey>` [checked] | **FALSE-POSITIVE** (1 screen) | 3 | That `testTag(...)` is invisible. Same-name overloads; skipping the `@Preview` caller | Bookmarks: bottom-nav tab, no deep link, no login. Loading state is transient |
| [#1886](https://github.com/android/nowinandroid/pull/1886) (2025-07) | Exclude the ime window inset at the snack bar | App shell file (NiaApp.kt) | **Search screen with keyboard open while a snackbar shows** (e.g. offline) [checked: issue #1864] | Literal upward walk: `NiaApp` -> `NiaApp` -> `MainActivity.setContent`; **no destination marker ever hit**. With shell rule: all 5 destinations [checked] | **OVER-BROAD** (1 right + 4 extra). Literal method without shell rule = MISS | 2 to Activity | Shell code sits above the nav graph; only Search has a text field; needs offline + keyboard state | Search: top-bar search icon, no deep link. Needs device offline and IME shown |
| [#1957](https://github.com/android/nowinandroid/pull/1957) (2025-09) | Fix punctuation and alignment for English text in RTL locales | Design system (Type.kt) | **All screens, in RTL locales**. In default locale the PR's updated screenshot PNGs show only ForYou + app shell changing [checked: PNG list]; other feature screens have no recorded screenshots, so unknown there | `NiaTypography` -> `NiaTheme` (Theme.kt) -> `MainActivity`; shell rule: all 5 destinations [checked] | **HIT** (but "everything" is a low-information answer) | 2 to Activity | That most of the change only shows with an RTL device locale | All screens; needs RTL locale (e.g. Arabic) to see the main effect |
| [#1855](https://github.com/android/nowinandroid/pull/1855) (2025-04, outside window) | Replace deprecated `centerAlignedTopAppBarColors` with `topAppBarColors` | Design-system component (TopAppBar.kt) + NiaApp.kt | **None visible** (deprecated alias swapped for its replacement) [inferred; not rendered] | `NiaTopAppBar` -> `NiaApp` -> shell: all 5 destinations (really only the 3 top-level ones show this bar, behind an `if`) [checked] | **FALSE-POSITIVE** (5, or 3 if the `if` could be evaluated) | 1 to shell | That an API rename has identical output; which destinations show the bar | Top bar on ForYou / Bookmarks / Interests tabs; no login |
| [#1673](https://github.com/android/nowinandroid/pull/1673) (2024-10, outside window) | Reduce icon sizes | Shared UI component (core/ui InterestsItem.kt) + TopicScreen.kt | **Interests list, Topic detail** (PR text + before/after screenshots) **and Search results** (not mentioned by the author; `InterestsItem` is used in SearchScreen) [checked] | Interests (`InterestsItem` -> `TopicsTabContent` -> `InterestsScreen` -> `InterestsRoute` composable -> list pane lambda -> `composable<InterestsRoute>`), Search (`InterestsItem` -> `SearchResultBody` -> `SearchScreen` -> `SearchRoute` -> `composable(route = SEARCH_ROUTE)`), Topic (`TopicHeader` -> `topicBody` -> `TopicScreen` x2 -> `composable<TopicRoute>`) [checked] | **HIT** (3 of 3). Against the PR description alone it would read as 1 extra, but the extra is real | 4-5 | `InterestsRoute` is both a route class and a composable; `topicBody` is a lowercase `LazyListScope` extension, not `@Composable`; Topic was registered in a second NavHost nested inside the Interests destination | Interests: tab. Topic: tap a topic (no deep link). Search: needs a typed query that matches topics. Demo data is enough |
| [#2014](https://github.com/android/nowinandroid/pull/2014) (2025-12) | Remove API 23+ connectivity check | Non-UI logic (network monitor) | **None visible** (dead SDK branch removed, minSdk is 23) [checked diff; behaviour inferred] | `isCurrentlyConnected` -> `isOnline` -> Hilt `@Binds` to `NetworkMonitor` -> `MainActivity` field -> `rememberNiaAppState` -> `NiaAppState.isOffline` -> `NiaApp` snackbar; shell rule: all 5 [checked at main, files unchanged] | **FALSE-POSITIVE** (5) | 6, one through DI | Resolving `@Binds` impl -> interface; knowing the refactor is behaviour-preserving | "Not connected" snackbar on any screen; needs device offline |
| [#1894](https://github.com/android/nowinandroid/pull/1894) (2025-07) | Refactor: Replace list initialization with emptyList() for clarity | Non-UI logic (network + database models) | **None visible** (`listOf()` -> `emptyList()`) [checked] | Models -> `OfflineFirstNewsRepository` -> (DI) `NewsRepository` -> `CompositeUserNewsResourceRepository` -> (DI) `UserNewsResourceRepository` -> ForYou/Topic/Bookmarks ViewModels; search repo -> SearchViewModel; plus `NiaAppState`. Result: ForYou, Topic, Bookmarks, Search + shell [checked]. Through `NiaDatabase` a file-level walk reaches everything | **FALSE-POSITIVE** (4-5 of 5) | 6-7, two through DI | That the edit is a no-op; data-layer symbols fan out to nearly every screen | n/a |
| [#2083](https://github.com/android/nowinandroid/pull/2083) (2026-03) | Upgrade to Gradle 9.4.0 | No visual (build) | None | Path rule (no `src/main` code/resources, no version catalog): NONE [checked] | **NONE-OK** | 0 | none | n/a |
| [#1970](https://github.com/android/nowinandroid/pull/1970) (2025-12) | Bump setup-java to v5 | No visual (CI) | None | Path rule (`.github/` only): NONE [checked] | **NONE-OK** | 0 | none | n/a |

## Extra PRs (not in headline totals)

| PR | Title | Category | Ground-truth screens | Walk result | Verdict | Hops | Judgement a script lacks | Reachability |
|---|---|---|---|---|---|---|---|---|
| [#1223](https://github.com/android/nowinandroid/pull/1223) (2024-12) | Empty search text is added in recent searches problem fix | Screen file + ViewModel | Search (blank query no longer searches / hides keyboard / lands in recents) [checked] | Search: `SearchTextField` -> `SearchToolbar` -> `SearchScreen` -> `SearchRoute` -> destination in `searchScreen()`; `SearchViewModel` -> `SearchRoute` default param [checked] | **HIT** | 4 | none beyond overload/preview handling | Search icon in top bar; needs typing a blank query |
| [#1760](https://github.com/android/nowinandroid/pull/1760) (2024-12) | Use TextButton instead of Button with Clickable in Settings Dialog | Screen-like file (SettingsDialog.kt) | Settings dialog (OK button) [checked] | `SettingsDialog` -> `SettingsDialog` -> `NiaApp` (`if (showSettingsDialog)`) -> Activity. **Settings is not a nav destination**, so no marker; shell rule says all 5 [checked] | **MISS** with nav-graph markers (HIT only if "feature-module top-level `*Dialog` composable" is added as a marker) | 2 to shell | Recognising a state-driven dialog as a screen | Gear icon in top bar on a top-level tab; no route, no deep link |
| [#2038](https://github.com/android/nowinandroid/pull/2038) (2026-03) | feat: updates `@DevicePreviews` to use the Devices object constants | core/ui file, IDE previews only | None at runtime [checked] | Symbol-level + "preview functions are dead ends" rule: NONE. File-level ("file contains a screen"): ForYou, Topic, Search, Interests [checked] | **NONE-OK** only with the multipreview rule; otherwise FALSE-POSITIVE (4) | 1 | Knowing an annotation class carrying `@Preview` is tooling-only | n/a |

## Totals per verdict

Main 10:

| Verdict | Count | PRs |
|---|---|---|
| HIT | 2 | #1957, #1673 |
| PARTIAL | 0 | |
| MISS | 0 (1 if the shell rule is not added: #1886) | |
| OVER-BROAD | 2 | #2142 (+4), #1886 (+4) |
| NONE-OK (no-visual correctly called) | 2 | #2083, #1970 |
| FALSE-POSITIVE (no visible change, screens reported) | 4 | #2089 (1), #1855 (5), #2014 (5), #1894 (4-5) |

- PRs with a real visible change: 4. Every truly affected destination was found in all 4 (recall 4/4), but exactly-right only 2/4, and one of those two is "all screens".
- PRs with no visible change: 6. Correctly silent on 2/6. Both correct ones are path-only (build/CI). All 4 that touch `src/main` Kotlin were falsely flagged.
- Strictly useful output (right screens, not "everything"): **1 of 10** (#1673). Add #2083/#1970 as trivially right.
- With the 3 extras: HIT 3, OVER-BROAD 2, MISS 1, NONE-OK 2-3, FALSE-POSITIVE 4-5 of 13.

## Failure patterns

1. **No notion of "visible".** 4 of 10 PRs edit UI or UI-feeding code with zero visual effect (test tag, deprecated-API rename, dead-branch removal, `listOf()` -> `emptyList()`). A reference walk reports screens for all of them. This was the most common failure.
2. **App shell sits above the nav graph.** NiaApp (top bar, nav bar/rail, snackbar, settings trigger), the theme, and MainActivity are callers of the nav host, not callees. Walking upward from them never meets a destination marker. The only script-able answer is "all screens", which is over-broad (#1886, #2142) or only accidentally right (#1957). Conditions like `if (isAtTopLevel)` or "keyboard is open" cannot be resolved.
3. **Shared infrastructure fans out to everything.** `Navigator`, `NavigationState`, repositories and data models are referenced by every feature. File-level walks return 4-5 of 5 screens; symbol-level trims a little (#2142: 5 -> 3) but not to the truth.
4. **State/config-dependent effects.** Even when the screen is right, seeing the change needs RTL locale (#1957), deep-link launch (#2142), offline + keyboard (#1886), or search results (#1673). The walk gives the screen, not the state.
5. **Screens that are not destinations.** Settings is a dialog toggled by a boolean in NiaApp (#1760). Nav-graph markers cannot name it.
6. **Grep-level ambiguity** (solvable with a real parser, but needed care by hand): same-name overloads (`BookmarksScreen` calls `BookmarksScreen`, `NiaApp` calls `NiaApp`); `InterestsRoute`/`SearchRoute` being both a route type and a composable; `@Preview` functions calling screens; lowercase lazy-scope extensions (`LazyListScope.topicBody`, `LazyStaggeredGridScope.newsFeed`) that emit UI but are not `@Composable`; destinations passed as lambdas (`topicDestination: NavGraphBuilder.() -> Unit`) and a NavHost nested inside another destination.
7. **Hilt DI hops.** Logic changes reach UI only through `@Binds` (impl -> interface) and `@Inject` fields. Plain reference search stops at the impl class.

Where it worked: a leaf composable in a feature or core/ui module with a small number of callers (#1673, #1223). Chains were 3-5 hops and unambiguous once overloads and previews were handled.

## What a screen-finder script for Compose + Navigation would concretely need

Markers (all three dialects occurred in this one repo within 26 months):
- Navigation-Compose string routes: `composable(route = X) { ... }`, `dialog(...)`, `navigation(...)`.
- Navigation-Compose typed routes: `composable<T> { ... }`, `dialog<T>`, `navigation<T>(startDestination = ...)`, inside `fun NavGraphBuilder.xxx(...)`.
- Navigation 3: `entry<T> { ... }` inside `fun EntryProviderScope<NavKey>.xxxEntry(...)`, collected in `entryProvider { ... }` and shown by `NavDisplay(...)`.
- Host markers (define the shell boundary): `NavHost(`, `NavDisplay(`, `setContent {`.
- Fallback name marker for non-destination screens: top-level `@Composable` in a `feature/*` module named `*Screen`, `*Route`, `*Dialog`.

Parsing rules:
- Parse Kotlin properly (tree-sitter or PSI), not grep: need function declarations with parameter lists (overload resolution by arity/named args), the enclosing function for each diff hunk, and annotations.
- Map a diff hunk to its enclosing top-level declaration; walk callers by symbol, not by file.
- Treat `@Preview` functions and functions under multipreview annotations (an `annotation class` that itself carries `@Preview`, e.g. `@DevicePreviews`, `@ThemePreviews`) as dead ends. Exclude `src/test`, `src/androidTest`, `src/test<Flavor>`.
- Follow non-`@Composable` UI emitters: extension functions on `LazyListScope`, `NavGraphBuilder`, `EntryProviderScope`.
- Follow lambdas: a call inside a trailing lambda or slot argument belongs to the enclosing function; a destination builder passed as a lambda parameter must be resolved at the call site.
- Disambiguate a type and a function with the same name (`composable<InterestsRoute>` vs `InterestsRoute(...)` call).
- ViewModel -> screen: link via the ViewModel type in a screen's parameter (`viewModel: XViewModel = hiltViewModel()`) or `hiltViewModel<XViewModel, ...>` in the entry.
- Hilt: read `@Binds`/`@Provides` to map impl -> interface, then continue from the interface's users.
- Shell rule: anything that reaches a host marker, the theme, or the Activity without passing a destination = "app shell / all destinations", reported as its own class, not as five screens.
- Cap fan-out: if a symbol reaches more than N% of destinations, report "broad/shared" instead of listing them.
- Non-visual pre-filter (cheap, would have fixed 1 of the 4 false positives, #2089, plus extra #2038): diff touches only `testTag(...)`/semantics strings, comments, imports, `@Preview` code, or annotation-only lines. It cannot catch behaviour-preserving refactors (#1855, #2014, #1894).
- Path rule for "no visual impact": no changes under `**/src/main/**` or flavor source sets, and no version-catalog change to UI libraries. Caveat: Compose/Material version bumps can change pixels; older PRs here that bumped dependencies touched 100+ screenshot PNGs [inferred from file counts, not opened].
- Use checked-in screenshot-test PNGs as a free oracle when present: a PR that updates `**/screenshots/*.png` names what visibly changed (#1957). Coverage here is only app shell, design-system components and ForYou.
- Run against the PR's own commit; module paths moved (`feature/x` -> `feature/x/impl`) and the nav library changed.

## App-level facts

- **Navigation definition**: hybrid. Destinations are declared per feature module (main: `feature/*/impl/.../navigation/*EntryProvider.kt` with `entry<XNavKey>`; keys in `feature/*/api`). They are assembled in one central place, `app/.../ui/NiaApp.kt` (`entryProvider { forYouEntry(); bookmarksEntry(); interestsEntry(); topicEntry(); searchEntry() }` + `NavDisplay`). Before 2025-12: per-feature `NavGraphBuilder.xScreen()` assembled in `app/.../navigation/NiaNavHost.kt`, plus a second NavHost nested in `InterestsListDetailScreen`. [checked]
- **Screens**: 5 destinations (ForYou, Bookmarks, Interests, Topic, Search) + Settings dialog (not a destination) + third-party OSS licenses activity. Top-level tabs: ForYou, Bookmarks, Interests. [checked]
- **Deep links**: one. `https://www.nowinandroid.apps.samples.google.com/foryou/{linkedNewsResourceId}` -> ForYou. No direct route into Bookmarks, Interests, Topic, Search or Settings from outside; they need taps. [checked]
- **Fake-data variant**: yes. `demo` flavor (`demoDebug`, app id suffix `.demo`) reads static `news.json`/`topics.json` from `core/network/src/main/assets`; `prod` needs a backend that is not public (README). [checked]
- **Login wall**: none. No auth code found. ForYou shows topic-selection onboarding until topics are followed; Bookmarks is empty until something is saved. [checked by grep; onboarding from code names]
- **Size**: 35 Gradle modules, 310 .kt files (241 in `src/main`, ~19.9k lines). [checked]
- **Walk time**: 10 whole-repo symbol greps took 0.13 s on this Mac [measured]. A grep/tree-sitter walk should be a few seconds per PR including git checkout of the PR commit [inferred]. Type-accurate resolution through the Kotlin compiler would need a Gradle build (minutes) and was not tried. By hand each non-trivial PR took roughly 5-10 minutes.
- **Screenshot tests**: Roborazzi PNGs are committed (app shell 17, design system ~97, ForYou 14). [checked]

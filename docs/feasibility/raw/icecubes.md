# Ice Cubes (Dimillian/IceCubesApp): static "PR -> affected screens" feasibility test

- Repo state walked: `main` at `98098b9` (2026-10-13). All walks ran on this one snapshot, not on each PR's merge commit (start symbols were confirmed to still exist; chains for the three oldest PRs may differ slightly from merge time; not checked).
- PR date range used: merged 2025-12-25 to 2026-10-12 (recent PRs were plentiful; no need to go back further).
- Nothing was built or run. Everything below is from reading diffs and source, plus a small regex/indent walker I wrote: `tools_icecubes/ic_walk.py` (not from the repo).
- "Walk result" counts are *screen-marker entries* (one per router case / sheet case / tab root / local presentation site). The whole app has about 111 such entries, so "111" means "everything".
- Items marked **(inferred)** were reasoned from code or PR text, not verified by running the app.

Verdict rule used (stated so results can be re-cut): HIT = all true screens found and extras <= 25% of the result; OVER-BROAD = all true screens found, extras > 25%; PARTIAL = some true screens missing; MISS = none found or rule gave the wrong answer.

## Results table

| # | PR | Title | Category | Ground-truth screens (decided first) | Walk result | Verdict | Hops | Judgement a script would lack | Reachability |
|---|---|---|---|---|---|---|---|---|---|
| 1 | [#2411](https://github.com/Dimillian/IceCubesApp/pull/2411) | Settings: add explanatory footers, split 3 toggles into sections | Screen file | Main Settings screen | `tab:settings`, `sheet:settings` (same view `SettingsTabs`, two presentations) | **HIT** | 1 | None. (Should dedupe the two entries by view type.) | Settings is a logged-out tab, so no account needed **(inferred)**. No URL. Openable via `TabIntent(.settings)` (App Intents/Shortcuts) or `SheetDestination.settings`. |
| 2 | [#2393](https://github.com/Dimillian/IceCubesApp/pull/2393) | Rework add/remove lists view | Screen file | "Add/remove from lists" sheet (`ListAddAccountView`) | `sheet:listAddAccount` | **HIT** | 1 | None for impact. | Needs login. Only setter is `AccountDetailContextMenu` (another user's profile -> menu). Payload is an `Account` object, so it cannot be built from a URL. No deep link. |
| 3 | [#2412](https://github.com/Dimillian/IceCubesApp/pull/2412) | Align notifications filter sheet styling | Screen file | Notifications filter sheet (`NotificationsPolicyView`) | `local-sheet: NotificationsPolicyView` presented from `NotificationsListView` | **HIT** | 1 | None for impact. It is NOT in the central router: found only because the walker also treats local `.sheet { }` blocks as markers. | Needs login (Notifications tab is not a logged-out tab) and a server where `currentInstance.isNotificationsFilterSupported` is true. Path: Notifications tab -> filter menu -> item. No deep link. |
| 4 | [#2434](https://github.com/Dimillian/IceCubesApp/pull/2434) | Increase visual contrast in poll UI | Shared component | Every screen that renders a status row, but only when the post has a poll: timelines, status detail, profile, notifications, explore, bookmarks/favourites, metrics, report sheet, reply/quote editor | 36 entries: 12 routes, 12 tabs, 9 sheets, 2 local, 1 window. 28 true, 8 extra (6 editor modes that show no status; Display-settings preview x2, whose placeholder post has no poll) | **HIT** (broad, 22% extra) | 4 to 9 | (a) Visible only if data has a poll. (b) Which editor modes embed a status (enum payload). (c) Preview uses placeholder data. (d) Picking ONE representative screen out of 28. Also missed one obscure true site: the "share as image" sheet. | Data-dependent. Status detail has the only URL scheme (`icecubesapp://host/.../<id>`) but it requires login. Logged out, the trending timeline may or may not contain a poll. |
| 5 | [#2467](https://github.com/Dimillian/IceCubesApp/pull/2467) | Red icons for destructive actions (report, delete) | Shared component | Status-row context menu on all status-list screens (delete = own post, report = others' post) + DM conversation message menu | 37 entries. 25 true, 12 extra (8 editor sheets + editor window, report sheet, Display-settings preview x2: all have the row but with `allowsHitTesting(false)` / `.disabled(true)`, so no menu) | **OVER-BROAD (+12)** | 2 to 9 | Interaction disabled by modifiers far from the changed code; menu items gated by ownership (own vs other's post) and `isRemote`. | Needs login for both actions **(inferred for report)**. Needs own post (delete) or a DM (conversation detail). Menu is a transient overlay: opening it needs a long-press or "..." tap, not just navigation. |
| 6 | [#2477](https://github.com/Dimillian/IceCubesApp/pull/2477) | New Bluesky theme set | Design system | Theme picker (Settings -> Display -> Theme, `ThemePreviewView`) gains one option. Rest of app changes only if the user selects it. | Type-level (`Theme`, `ColorSetName`): 111 entries = whole app. The right screen is in there at 2 hops (`availableColorsSets` -> `ThemePreviewView`). | **OVER-BROAD (+110)** | 2 (true one) | Knowing the change is additive data (a new list entry), so only the list's renderer matters, not every reader of `Theme`. `Theme` is injected through `@Environment` into nearly every view. | No login **(inferred)**. Settings -> Display -> Theme is a plain `NavigationLink(destination:)`, two taps below Settings; no route, no URL. `RouterPath.settingsStartingPoint = .display` exists in code and could open Display directly, but only programmatically. |
| 7 | [#2510](https://github.com/Dimillian/IceCubesApp/pull/2510) | Filter trailing-dot server aliases from login suggestions | Non-UI logic (network client) | Add Account sheet and Add Remote Timeline sheet (server suggestion lists) | `sheet:addAccount`, `local-sheet: AddAccountView` (from Settings), `sheet:addRemoteLocalTimeline` | **HIT** (conditional) | 2 | The changed helper is a method in `extension Array where Element == InstanceSocial`. Matching it by bare name (`suggestions`) hits unrelated identifiers and returns 111. It only works if the script matches the call with its argument label (`suggestions(matching:`) or resolves the extension's element type. | Add Account sheet is auto-presented on launch when logged out, so no account needed **(inferred)**. Add Remote Timeline: Settings -> Remote timelines -> add. Both need the live instances.social API; whether a trailing-dot entry shows up depends on live data. No deep link. |
| 8 | [#2391](https://github.com/Dimillian/IceCubesApp/pull/2391) | Fix line-start dash rendering in status content | Non-UI logic (model/formatter) | Anywhere server HTML text is rendered: all status-list screens, profile bio, DMs, edit history, collection description. Roughly 35 entries **(estimate, not exhaustively checked)**. Visible only for posts with a line starting `- `, `* ` or `+ `. | Type-level (`HTMLString`): 111 = whole app. Starting from the six files that read the rendered output instead: 65. | **OVER-BROAD (+~76)** | 2 to 7 | `HTMLString` is a field of almost every model, so type references reach everything. Narrowing needs data flow inside the type (private `handleNode` -> `asMarkdown` -> attributed string -> `EmojiText`), and even then display names share the same view. Data-dependent visibility. | Needs a post with that exact text shape. Logged-out trending timeline might contain one by chance. Otherwise needs login + posting a test status. |
| 9 | [#2501](https://github.com/Dimillian/IceCubesApp/pull/2501) | Bump wishkit-ios 5.1.2 -> 5.2.1 | No-visual (dependency bump) | Expected none. But the release notes quoted in the PR say the feedback board "now shows a floating chat button by default". The app shows `WishKit.FeedbackListView()` in Settings -> Feature Requests. So one screen probably changes **(inferred from release notes, not verified)**. | Simple rule ("only `project.pbxproj` + `Package.resolved` changed -> no visual impact") says: none. | **MISS** (rule gives a probable false negative) | n/a (package -> `import WishKit` -> `WishlistView` would be 1 hop) | Reading third-party release notes. A script could at least map bumped package -> files importing it -> screens, and flag "possible". | No login **(inferred)**. Settings -> Feature Requests (`NavigationLink`, not on Mac Catalyst). Needs network to WishKit; a commit in the bump mentions a remote kill switch, so the button may not appear. |
| 10 | [#2503](https://github.com/Dimillian/IceCubesApp/pull/2503) | Fix two translations that lost `%@` (pl, ca) | No-visual / **localization** (text does change) | Tag-group editor duplicate-name warning (Polish only); server list rows in Add Account and Add Remote Timeline (Catalan only) | Key -> source grep -> enclosing view -> marker: `sheet:addTagGroup`, `sheet:editTagGroup`, `sheet:addAccount` (+ local), `sheet:addRemoteLocalTimeline` | **HIT** (conditional) | 1 | Keys contain `%@` but source uses Swift interpolation (`"instance.list.posts-\(...)"`), so matching must strip format specifiers and match the literal fragment. Locale and the trigger state (entering a duplicate group name) are needed to see it. | No login **(inferred)**. Needs device language pl or ca. Tag group warning needs an existing group with the same name. |

### Extra spot-checks (not counted in totals)

| PR | What | Result |
|---|---|---|
| [#2514](https://github.com/Dimillian/IceCubesApp/pull/2514) blocked/muted pagination (view model + endpoint enum) | Truth: Blocked list and Muted list (2 routes), visible only past the first page. | `AccountsListViewModel` -> `AccountsListView` -> 7 routes (followers, following, favouritedBy, rebloggedBy, accountsList, blocked, muted). OVER-BROAD (+5): the changed lines sit inside `case .blocked/.muted` of a mode switch, and the same view serves all 7 routes. The endpoint enum `Accounts` at type level gives 111. |
| [#2350](https://github.com/Dimillian/IceCubesApp/pull/2350) debug logging flag in `IceCubesApp.init()` | Truth: no visual impact (inside `#if DEBUG`, registers a UserDefaults logging flag). | Walk from the enclosing type `IceCubesApp` reports 7 screens (views that read its static members). False positive. A "no Swift changed" rule cannot say no-visual here; a `#if DEBUG` rule could. |

## Totals per verdict (10 PRs)

| Verdict | Count | PRs |
|---|---|---|
| HIT | 6 | #2411, #2393, #2412 (clean); #2434 (8 extras, data-conditional); #2510 (needs label-aware member matching); #2503 (needs interpolation-aware key matching) |
| PARTIAL | 0 | |
| OVER-BROAD | 3 | #2467 (+12), #2477 (+110), #2391 (+~76) |
| MISS | 1 | #2501 (no-visual rule wrong, inferred) |

By category:
- Screen file edited directly: 3/3 clean HIT, 1 hop each.
- Shared component / design system: 1 HIT (broad), 2 OVER-BROAD.
- Non-UI logic: 1 conditional HIT (#2510; OVER-BROAD at 111 with bare-name matching), 1 OVER-BROAD (#2391). The uncounted spot-check #2514 was also OVER-BROAD.
- No-visual: the simple rule was wrong for the dependency bump (probably) and not applicable to localization (text changes); it also cannot handle a Swift-touching no-op (#2350).

Honest reading: the walk never lost the true screen (no PARTIAL, and the one MISS is a rule gap, not a walk failure). Its weakness is precision. For anything below a screen file it tends to return a large share of the app, and it cannot say which single screen and which data would actually show the change.

## Failure patterns

1. **Hub types make everything reachable.** `Theme` (environment-injected into almost every view), `HTMLString`/`Status`/`Account` (fields of every model) and endpoint enums fan out to all ~111 entries. Type-level "who uses this" is useless for these; member-level helps only if the script also understands data flow inside the type.
2. **One view, many destinations, selected by an enum payload.** `StatusEditor.MainView` backs 8 sheet cases, `AccountsListView` 7 routes, `TimelineView` 5 routes + 5 tabs. A change in one mode's branch is reported for all modes (#2434 extras, #2514).
3. **Visibility depends on data or state, not structure.** Poll present, post owned by me, post starting with a dash, locale pl/ca, server feature flag, second page of a list. The walk says where the code is mounted, not when it draws. Related: `.allowsHitTesting(false)`, `.disabled(true)`, `showActions: false`, placeholder data make a mounted component inert (#2467).
4. **Name-only member matching is unsafe.** `suggestions` as a bare name matched unrelated code and exploded to 111. Swift extension methods, enum cases and common property names need label-aware or type-aware matching.
5. **"No Swift changed" is not "no visual change".** Dependency bumps can change UI of embedded third-party views (#2501); string catalogs change text (#2503). Conversely Swift changes can be invisible (#2350).
6. **Local presentations sit outside the router.** About 40 of the ~111 markers are local `.sheet`/`.popover`/`.fullScreenCover`/`NavigationLink(destination:)`; a router-only script would have missed #2412 and the true screen of #2477.
7. **Impact is the easy half; reachability is harder.** Most routes carry model objects (`Account`, `Status`, `Conversation`, `Instance`), so even a known route cannot be opened from a URL. See app facts.

## What a screen-finder script for SwiftUI would concretely need

Markers (all seen in this repo):
- Central route map: `switch` inside `navigationDestination(for: RouterDestination.self)`; each `case .x:` body -> view constructed there (`AppRegistry.swift`, `withAppRouter`).
- Central sheet map: `switch` inside `sheet(item:)` over `SheetDestination` (`withSheetDestinations`).
- Tab roots: `AppTab.makeContentView` switch (`Tabs.swift`).
- Local presentations: trailing-closure bodies of `.sheet(`, `.fullScreenCover(`, `.popover(`, `.navigationDestination(isPresented:`, `.inspector(`; `NavigationLink(destination: X())`; first closure of `NavigationLink { X() } label: { }` (but NOT `NavigationLink(value:)`, whose closure is the label).
- Scene roots: `WindowGroup(...)` bodies (editor and media windows on Mac/iPad), the `App` struct.
- Extension roots: `UIHostingController(rootView:)` in share/action extensions; `Widget` bodies. (My walker stops at these; it does not label them.)

Parsing rules:
- Declarations by regex with modifiers; block extent by indentation (repo is swift-format 2-space, so this was reliable); multi-line signatures need the "skip to line that opens the body" fix.
- Nested namespaces: `extension StatusEditor { struct MainView }` is referenced as `StatusEditor.MainView` outside and `MainView` inside. 10+ short names are declared more than once (`Context`, `Mode`, `State`, `Action`...), so qualify names.
- Upward step: from a View type follow only into other view-like types (`View`, `ViewModifier`, `*Representable`, `ToolbarContent`, `App`, `Scene`) or members returning `some View`; from non-view types (view models, clients) follow into anything until a view is reached. Without this rule a walk from `SettingsTabs` escaped through the `AppTab` enum to 68 screens.
- Extensions on external types (`extension View { func withAppRouter() }`): switch from type to member and follow the member name; match calls with their first argument label.
- Diff -> start symbols: enclosing type and member of each changed line; for members of hub types use member-level references and skip references inside the declaring type; for added enum cases/new types follow only the new symbols.
- Enum-payload narrowing (optional, heuristic): if changed lines are inside `case .x` of a switch over a mode enum, keep only marker sites whose constructor passes `.x`.
- Inertness filters: drop sites wrapped in `.allowsHitTesting(false)` / `.disabled(true)` when the change is interaction-only; flag `placeholder()` data.
- Non-Swift inputs: `.xcstrings` key -> literal-fragment grep (strip `%@`, `%lld`; source uses `\( )` interpolation) + locale list from the JSON; `Package.resolved` bump -> `import <Module>` files -> walk, flagged "possible".
- `#if DEBUG`, `#if os(visionOS)`, `#if targetEnvironment(macCatalyst)` blocks should tag results by build/platform.
- Output should rank, not just list: shortest chain first, and collapse entries by view type (36 entries in #2434 are 10 distinct views).

## App-level facts

- **Navigation definition: mostly central, with a scattered tail.**
  - `Packages/Env/Sources/Env/Router.swift`: `RouterDestination` (28 cases), `SheetDestination` (25 cases), `RouterPath` (`navigate(to:)`, `presentedSheet`).
  - `IceCubesApp/App/Router/AppRegistry.swift`: the two switches mapping those enums to views.
  - `IceCubesApp/App/Tabs/Tabs.swift`: `AppTab` (19 cases) and `makeContentView`.
  - Scattered: 17 local `.sheet/.fullScreenCover/.popover/.navigationDestination` call sites outside the router file and 23 `NavigationLink` sites (most Settings sub-pages are `NavigationLink(destination:)`, not routes).
  - Windows for editor/media in `IceCubesApp/App/Main/IceCubesApp+Scene.swift`.
- **Deep links:** URL scheme `icecubesapp://` is registered. Its handler (`SafariRouter.swift` -> `RouterPath.handleDeepLink`) rewrites to `https://` and opens only a status detail, and only when logged in (`client.isAuth`) and the last path component is a numeric id. No URL opens any other route, sheet or tab. `TabIntent` (App Intents) can select a tab; `PostIntent` opens the composer.
- **Preview / mock data:** 17 files have `#Preview`/`PreviewProvider` (12 app/package views, 5 widgets). Models have `placeholder()`/`placeholders()` statics (Status, Account, Notification, Conversation, Relationship) used for redacted loading states and the Display-settings preview. No demo mode, no launch-argument or UI-test mock switch found (grep for `ProcessInfo...arguments`, demo/mock flags: nothing).
- **Without an account (inferred from code, not run):** logged-out tabs are Timeline and Settings (`AppTab.loggedOutTab()`). Timeline shows the Trending timeline of the default server `mastodon.social`, and the Add Account sheet is auto-presented on first appear. Settings and its sub-pages (Display/Theme, Remote timelines, Tag groups, Feature Requests) have no auth gate in code. Public status detail, profiles and hashtag timelines should be reachable by tapping through the trending timeline. Notifications, Messages, Profile, Lists, Bookmarks, composer, context-menu delete/report and the deep link all need a Mastodon account. All content is live network data.
- **Script run time:** 408 non-test Swift files. Indexing 0.1 s; a walk took 0.01 s (screen files) to about 4.4 s (hub types, naive rescan of every file per symbol) in plain Python on this machine. With a token index it would be well under 1 s per PR **(estimate)**. No build, no SourceKit needed for this level of accuracy.

## Caveats on this measurement

- 10 PRs is a small sample; categories were chosen by me, so the split says more about categories than about the PR population.
- Ground truth came from reading diffs and descriptions; no screenshots were opened and nothing was run.
- Walks were on current `main`, not each merge commit.
- Start symbols were extracted from diffs by hand using the stated rule (enclosing type/member of changed lines); the diff-parsing step itself was not scripted.
- #2434's HIT depends on the 25% threshold; at a stricter threshold it is OVER-BROAD (+8).

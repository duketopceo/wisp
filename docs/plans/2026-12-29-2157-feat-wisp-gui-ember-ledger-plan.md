---
title: Wisp GUI Ember Ledger Redesign - Plan
type: feat
date: 2026-12-29
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
---

# Wisp GUI Ember Ledger Redesign - Plan

## Goal Capsule

- **Objective:** a Linux user on Omarchy can open the Wisp desktop app and read, start, follow, and audit work in a composed, legible interface. Every page, control, status, empty state, error state, loading state, offline state, and running state belongs to one visual system, in both dark and light themes.
- **Means:** replace the current card-stack styling with the Ember Ledger direction across the Quickshell/QML app, driven by a revised token contract and existing `CoreService` boundary (KTD1, KTD2).
- **Authority:** this plan; then repository `AGENTS.md`; then the completed core and GUI plan at `docs/plans/2026-12-29-0145-feat-wisp-rust-core-gui-plan.md` for unchanged contracts; then the current QML source.
- **Stop conditions:**
  - A desktop action, page, state, or data field is lost to fit the redesign.
  - Any app QML uses a literal colour instead of a Theme token.
  - Dark or light theme fails the existing text and button contrast floors.
  - A page depends on the website, browser sidebar, frozen shell plugin, terminal UI, or legacy standalone settings window.
  - The redesign changes the daemon protocol or asks `CoreService` to own presentation policy.
- **Execution profile:** implement in unit order in one branch and pull request. Run local unit and static checks after each unit. Regenerate and inspect QML snapshots in a controlled Qt 6 QML environment (Linux container or remote host when local Qt 6 is absent); do not claim visual completion when the renderer was unavailable.
- **Tail ownership:** the implementing agent finishes the plan, regenerates and inspects snapshots in a Qt 6 environment, opens the PR, watches required checks, resolves review findings, and merges only after the PR is green. The owner performs only the final live desktop smoke test on Omarchy.

---

## Product Contract

### Summary

Wisp gets a complete desktop-app visual redesign called **Ember Ledger**. It keeps the existing Quickshell/QML architecture, pages, IPC, actions, and data. It changes the visual contract, composition, hierarchy, states, and focus treatment across the whole app.

### Problem Frame

The current `apps/wisp-gui` app is functional but reads like a styled prototype:

- Four pages are vertical stacks of identical `WCard` boxes with borders and gaps. Lists become nested boxes instead of readable records.
- The dark theme is warm ember; the light theme switches to an unrelated blue accent. The product loses one identity in light mode.
- Command, Run, Receipts, and Settings all use the same title-plus-cards rhythm, so their different jobs do not shape their layouts.
- Run shows a fixed 38 percent progress bar while a task is running. That number is invented and misstates progress the core does not report.
- Receipts stacks a 100-row list above its detail pane. Reading a receipt means scrolling past the list every time.
- Settings filters and actions scroll away with the settings. Rows are boxed rather than ruled, and dirty/saved state is visually weak.
- Primary pages other than Receipts have no snapshot scenes, so layout regressions on Command, Run, and Settings are not guarded.
- The existing snapshot learnings require explicit default widths, settling, and copy-key tests. A redesign that ignores them can produce green goldens for a collapsed or wrong-text screen.

### Key Decisions

- **Desktop app scope only** — the redesign covers every visible surface of the Wisp desktop app, not the website or browser sidebar. (session-settled: user-directed 2026-12-29 — "website is fine. app for desktop and all other when using the app interface and actions. not the site or sidebar.") Governs R1, R8.
- **Keep Quickshell/QML and the token pipeline** — this is a visual-system and composition change, not a stack change. Governs R2, R10.
- **Ember Ledger is the visual direction** — warm dark charcoal or bone paper, one ember accent in both themes, ruled sections instead of card grids, monospaced editorial hierarchy. Governs R2, R3, R4, R5, R6, R7.
- **No invented progress** — running work is shown as active, not as a fabricated percentage or determinate bar. Governs R5.
- **Preserve every existing action and state** — this is a redesign, not a feature removal or protocol change. Governs R8, R9.

### Requirements

- **R1 — Desktop-only coverage.** Every page, tab, dialog-free state, control, status, error, empty, loading, offline, and running presentation in `apps/wisp-gui` uses the redesigned system. The website, browser extension/sidebar, frozen `shell-plugin/`, terminal UI, and legacy `shells/settings` window are not modified.
- **R2 — One token theme.** `apps/wisp-gui/theme/tokens.json` remains the source of truth for colour, type, spacing, radius, and motion. Dark and light themes share one ember identity. `Theme.qml` is generated, not hand-edited. All app QML uses Theme roles; no literal colours.
- **R3 — Composed shell.** The app has a clear masthead, primary navigation, core status, and offline banner. Navigation preserves tab state and keyboard operation. The shell feels like a desktop operator tool, not a web dashboard.
- **R4 — Command page.** Starting a task is the dominant action. Recent tasks read as a compact ledger. Loading/submitting, empty, error, and long-task states remain explicit and operable.
- **R5 — Run page.** The selected task is the main instrument; all tasks are a secondary list. Running, waiting-for-input, failed, cancelled, done, and empty states are distinct. No determinate progress bar appears unless the core supplies real progress. Stop and Refresh remain available with clear enablement.
- **R6 — Receipts page.** The receipt list and selected receipt form a master-detail workspace. Task, status, proof, failing check, evidence excerpt, and trace steps have a clear hierarchy. List/detail loading, empty, selection, and error states remain distinct.
- **R7 — Settings page.** Search and reload stay reachable while the list scrolls. Setting rows are ruled records with clear value, changed, saving, saved, offline, empty, and error states. Editing and saving behavior is unchanged.
- **R8 — Behavior parity.** Existing `CoreService` methods, model helpers, request payloads, task selection, cancellation, receipt opening, config drafts, saving, and theme-mode synchronization behave as before. No daemon or IPC contract changes.
- **R9 — Accessibility and motion.** Every interactive control is keyboard reachable with visible focus. Text and button contrast pass existing floors in both themes. State transitions stay within 120–180 ms; no mount animation, bounce, or fake loading.
- **R10 — Verification coverage.** App component snapshots exist and are regenerated, and primary pages have explicit snapshot scenes and goldens for their key states. Copy keys and state text are tested so a golden cannot pass with a raw key. Static guards catch hardcoded colours, direct socket access in pages, and missing page states.

### Scope Boundaries

**In scope:** `apps/wisp-gui` QML, `apps/wisp-gui/theme/tokens.json`, generated `Theme.qml`, `scripts/ui/gen_theme.py` if the token schema grows, app-facing snapshot scenes and goldens, app tests, and design notes needed to maintain the system.

**Out of scope:**

- `site-app/`, `site/`, `site-3d/`, and any production website surface.
- `browser-extension/` and any in-browser sidebar presentation.
- `shell-plugin/` while its freeze holds.
- `wisp/tui.py` or other terminal presentation.
- `shells/settings/` legacy settings window.
- New task capabilities, new IPC commands, daemon-side progress reporting, user accounts, settings schema changes, or persistence changes.

**Considered and not built:** adding live percentage progress to the Run page. The core does not report progress, and inventing one would violate honest status. Evidence that changes this call is a real core progress field with a defined denominator.

### Sources

- Current app shell and pages: `apps/wisp-gui/shell.qml`, `apps/wisp-gui/pages/`.
- Current components and tokens: `apps/wisp-gui/components/`, `apps/wisp-gui/theme/tokens.json`, `scripts/ui/gen_theme.py`.
- Existing scene harness: `tests/qml/harness/`, `tests/qml/harness/scenes.json`, `scripts/ui/snap.py`.
- Protected behavior contracts: `tests/test_gui_app.py`, `tests/test_gui_theme.py`, `tests/test_copy.py`.
- Prior completed plan, referenced without reopening: `docs/plans/2026-12-29-0145-feat-wisp-rust-core-gui-plan.md`.
- Snapshot lessons: `docs/solutions/test-failures/snapshot-goldens-do-not-catch-wrong-copy.md`, `docs/solutions/test-failures/snapshot-golden-collapses-without-default-width.md`, `docs/solutions/test-failures/replay-and-scenario-tests-fail-when-a-person-uses-the-desktop.md`.

---

## Planning Contract

### Key Technical Decisions

- **KTD1 — Extend the existing token and Theme pipeline rather than bypassing it.** Keep `tokens.json` as the only palette source. Update `Theme.qml` by running the generator. If new semantic roles are needed, add them to tokens, generator, contrast tests, and every theme together. Do not introduce component-local colours, alpha computations, or a second theme singleton.
- **KTD2 — Use a token-level palette revision for one ember identity.** Keep the existing role names (`canvas`, `surface`, `raised`, `ink`, `inkMuted`, `keyline`, `accent`, `accentInk`, `ok`, `fail`, `warn`, `info`, `focus`, `selection`, `overlay`) so existing QML contracts remain readable. Recolour both themes so dark is warm charcoal and light is warm bone/paper, with an ember-family accent in both. `accentInk` must still pass contrast on `accent` and `fail`.
- **KTD3 — Ruled ledgers replace card stacks.** Ordinary page sections use a label, whitespace, and a 1px hairline divider. `WCard` is reserved for contained exceptional states such as offline, empty, or blocking error panels, not every row and form. Rows use a 1px bottom separator and a hover/selection background; active rows use an accent rail or edge, not a fully boxed mini-card.
- **KTD4 — Each page gets a job-shaped layout.** Command uses a dominant command band above a ruled recent-task ledger. Run uses a selected-task inspector plus a task ledger. Receipts uses a two-pane master-detail layout with independent scrolling. Settings uses a fixed toolbar above a scrolling ruled list. Run and Receipts stay side-by-side at 720×520: the secondary ledger/list takes one-third of the content width clamped to 220–280 px, and the inspector/detail takes the remainder. The layouts must still work at the current 720×520 minimum.
- **KTD5 — Honest activity state.** Remove the fixed 38 percent Run bar. Running is represented by status badge, elapsed seconds when supplied, current-step label, and text. No determinate bar is drawn without real progress data.
- **KTD6 — Preserve the CoreService boundary.** Pages may read service properties and call existing service methods only. `CoreService.qml` remains the sole owner of Quickshell `Socket`, `SplitParser`, socket paths, and config flattening. Presentation changes stay in QML and, where needed, pure model helpers.
- **KTD7 — Snapshot scenes follow the harness rules.** Any new standalone scene has an explicit default width/height. Binding-driven state scenes set a settle time. Page scenes include variants for loading, empty, success, error, offline, and active/running where applicable. Add tests that fail when copy keys are missing rather than trusting a golden image alone.
- **KTD8 — QML verification when the renderer is absent locally.** The renderer is not installed on this Mac. Use unit tests, Python checks, and `qmllint` where available. Regenerate and inspect snapshots in a controlled Linux Qt 6 offscreen container or remote Qt host. Do not fabricate golden images or mark the render gate complete without an actual render.

### High-Level Technical Design

The boundary stays one-way: `CoreService` owns the socket and exposes state; the shell selects a page; pages render state and call existing service methods; shared components consume only Theme tokens and props.

```mermaid
flowchart LR
  Core[wispd socket] <--> Service[CoreService.qml]
  Service --> Shell[shell.qml]
  Shell --> Command[Command.qml]
  Shell --> Run[Run.qml]
  Shell --> Receipts[Receipts.qml]
  Shell --> Settings[Settings.qml]
  Command <--> Service
  Run <--> Service
  Receipts <--> Service
  Settings <--> Service
  Model[lib/model.js] --> Command
  Model --> Run
  Model --> Receipts
  Model --> Settings
  Tokens[tokens.json] --> Theme[Theme.qml]
  Theme --> Shell
  Theme --> Components[W components]
  Components --> Command
  Components --> Run
  Components --> Receipts
  Components --> Settings
```

Status presentation is a mapping, not a new state machine. Redesign preserves the existing mappings while changing their visual treatment:

```mermaid
stateDiagram-v2
  [*] --> notDone
  notDone --> running: task starts
  running --> done: proof passes
  running --> failed: task fails
  running --> confirm: waiting for user
  running --> cancelled: user stops task
  done --> [*]
  failed --> [*]
  confirm --> running: input accepted
  cancelled --> [*]
```

### Design Direction

**Visual thesis:** an operator's ledger lit by an ember. It should feel like a precise desktop instrument: quiet surfaces, strong type, compact ruled records, one warm accent, and clear status lamps. It is not a marketing page, not a SaaS dashboard, and not card soup.

**Content hierarchy:**

- Masthead brand and navigation: small, confident, persistent.
- Page title: one large heading with a short descriptive line.
- Primary action: one accent-filled control per page context (Run task; Save is per-row but secondary; Stop is danger).
- Records: labels in muted small type, values in ink, IDs and timings in mono, statuses as lamp plus word.
- Evidence and proof: text and tone, never hidden behind decorative containers.

**Interaction plan:**

- Keyboard tab order follows visual order. Tab moves through controls and rows; Enter/Space activates the focused row or button; Escape is not needed because there are no overlays.
- Hover and focus are distinct: hover raises the row or control, focus draws a 2px `Theme.focus` ring.
- State transitions for hover/selection/status use 120–180 ms and no bounce. Page switches are immediate; no entrance animation.
- Running/status indicators may update in place but must not imply completion without proof.

**Palette discipline:** three neutral surfaces per screen maximum (`canvas`, `surface`, `raised`), plus status colours only where they communicate status or destructive action. Accent is limited to primary action, active navigation/selection, focus, and the ember brand mark.

### Assumptions

- The app runs on Omarchy with Quickshell and Qt 6. The current minimum window remains 720×520; default remains 980×720.
- JetBrains Mono NF is available on Omarchy. The app stays monospaced; no new font dependency is added unless the owner explicitly approves one.
- Existing app-local strings stay in the copy table. One new key, `ui.receipts.loading.list`, is added to `wisp/copy.py` for the receipt-list loading line and regenerated into `apps/wisp-gui/lib/copy.js`; `tests/test_copy.py` must pass.
- Snapshot goldens can be regenerated on Linux with Qt 6 QML; the Mac may only support static and unit checks.

### Risks & Dependencies

- **Risk: QML renderer unavailable locally.** Mitigation: run the offscreen renderer in a controlled Linux Qt 6 container or remote Qt host; if that cannot be made to work, return a blocker instead of waiving the render gate.
- **Risk: layout breakage at 720×520.** Mitigation: avoid fixed widths larger than available space, test both default and minimum widths, and keep Receipts panes bounded.
- **Risk: losing behavior during a large QML rewrite.** Mitigation: preserve service contracts and existing test assertions, then add page-level state checks.
- **Risk: visual regression hidden by old goldens.** Mitigation: update every changed component golden and add primary-page scenes before declaring done.

---

## Implementation Units

### U1. Theme tokens and shared primitives

- **Goal:** establish the Ember Ledger token contract and restyle the five shared components so every page inherits one visual language.
- **Requirements:** R2, R3, R9.
- **Dependencies:** none.
- **Files:** `apps/wisp-gui/theme/tokens.json`, `scripts/ui/gen_theme.py` (only if new roles are required), `apps/wisp-gui/theme/Theme.qml`, `apps/wisp-gui/components/WBadge.qml`, `apps/wisp-gui/components/WButton.qml`, `apps/wisp-gui/components/WCard.qml`, `apps/wisp-gui/components/WField.qml`, `apps/wisp-gui/components/WTabBar.qml`, `tests/test_gui_theme.py`, `tests/qml/harness/scenes.json`, `tests/qml/snapshots/dark/1x/`, `tests/qml/snapshots/light/1x/`.
- **Approach:**
  1. Recolor both palettes to warm charcoal and warm bone, with one ember-family accent in both. Keep existing role names. Raise contrast if needed, never lower the existing floors.
  2. Set a deliberate type scale and spacing rhythm. Keep the monospaced family. Tighten motion tokens so app state transitions stay in the 120–180 ms band; remove or stop using the old slow 260 ms value for app chrome.
  3. Restyle `WButton`: stronger primary, hairline secondary, quiet text action, danger fill, disabled state, hover/pressed transitions, visible focus ring, 40 px minimum height.
  4. Restyle `WField`: 44 px frame, label in muted small type, accent/focus border, hover background, accessible role/name unchanged.
  5. Restyle `WBadge`: compact lamp-and-word status, readable in both themes; do not render it as a large bordered pill. Keep all nine states.
  6. Restyle `WCard`: flatten it into a controlled panel used for exceptional states, with a hairline border, no shadow, and moderate radius. Do not use it as the default wrapper for every page section.
  7. Restyle `WTabBar`: masthead-style tabs with active ink, muted inactive text, a 2 px ember underline, and visible focus. Remove filled selection blocks. Preserve `tabs`, `current`, `selected` contract and keyboard activation.
  8. Update component scenes if prop requirements change and regenerate only the affected snapshots after rendering.
- **Patterns to follow:** existing generated-theme contract in `tests/test_gui_theme.py`; existing component API and screen-reader roles.
- **Test scenarios:**
  - Every palette passes existing text, muted-text, state, accent-button, and danger-button contrast checks in dark and light.
  - `Theme.qml` exactly matches generator output.
  - All app QML files except the generated theme contain no hex colour literals.
  - Every app component has a scene whose source points at the component, and every W scene has dark and light goldens.
  - WButton remains keyboard-activatable and exposes the same enabled/disabled behavior.
  - WTabBar exposes `Accessible.PageTab` and reports selected state for the current tab.
- **Verification:** unit tests for tokens/theme/components pass; affected component goldens are regenerated and visually inspected; no page-level component depends on old card styling.

### U2. Shell masthead, status frame, and Command page

- **Goal:** make the app frame feel like a desktop instrument and give Command a clear primary action and ledger-like recent tasks.
- **Requirements:** R1, R3, R4, R8, R9.
- **Dependencies:** U1.
- **Files:** `apps/wisp-gui/shell.qml`, `apps/wisp-gui/pages/Command.qml`, `tests/test_gui_app.py`, `tests/qml/harness/FixtureService.qml`, `tests/qml/harness/scenes.json`, `tests/qml/snapshots/dark/1x/`, `tests/qml/snapshots/light/1x/`.
- **Approach:**
  1. Add a masthead: compact Wisp wordmark/ember mark at left, redesigned tabs in the center/left, and a core status lamp + word at right. Keep the existing tab names and `openTab` behavior.
  2. Keep the offline banner below the masthead as a ruled warning strip with the same messages and Retry action. Use an accent/warning edge, not a floating card.
  3. Restyle Command as a page header plus a dominant command band: one large task field, a clear Run task action, a quiet Clear action, and an inline error band. Keep submit-on-Enter, disabled logic, submitting label, and error semantics.
  4. Replace the recent-task card grid with a ruled ledger: section label, count/hint, rows separated by hairlines, task line and ID, status badge at right, full-row hover/focus/click/keyboard activation. Limit remains the first six tasks.
  5. Preserve the page’s `submitted` and `openTask` signals and all service calls.
  6. Ensure the 720×520 minimum does not clip the command field, actions, or recent list; long task names elide, not overflow.
  7. Extend `FixtureService` with the app service surface Command, Run, and Settings read: `online`, `submitting`, `commandError`, `runError`, `selectedTask`, `taskNames`, `selectedTaskInfo`, `config`, `configError`, `configSaving`, `configSaved`, and the remaining error fields, plus recorder methods `submitTask`, `cancelTask`, `refreshStatus`, and `setConfig`. Drive them from existing `_fixture` mods so each page state is renderable.
  8. Add Command page scenes for empty, ready, submitting, error, and recent-task states at the default 980×720 size; regenerate and inspect dark/light goldens.
- **Patterns to follow:** current keyboard and accessible handlers in `Command.qml`; shell wiring test assertions in `tests/test_gui_app.py`; existing `_fixture` style in `tests/qml/harness/scenes.json`.
- **Test scenarios:**
  - Offline state shows the connecting or offline message and Retry invokes status refresh.
  - Submitting a non-empty task calls the existing submit path; success clears the draft and emits `submitted`; failure leaves the error visible.
  - Empty draft keeps Run task disabled; Clear clears both draft and field.
  - Recent task row opens the selected task on click, Enter, and Space.
  - Core status reflects online/offline/running without changing tab state.
  - At default and minimum widths, command controls remain visible and no horizontal scroll is introduced.
  - Command page scenes render both themes with loaded, submitting, error, and recent-task fixtures.
- **Verification:** existing GUI app contract tests pass; FixtureService supports every app service property the page reads; Command page goldens are regenerated and inspected in a Qt 6 environment; keyboard/focus path is intact.

### U3. Run page task inspector and ledger

- **Goal:** make the selected task easy to read and operate, remove invented progress, and turn all tasks into a quiet secondary ledger.
- **Requirements:** R1, R5, R8, R9.
- **Dependencies:** U1, U2.
- **Files:** `apps/wisp-gui/pages/Run.qml`, `tests/test_gui_app.py`, `tests/qml/harness/scenes.json`, `tests/qml/snapshots/dark/1x/`, `tests/qml/snapshots/light/1x/`.
- **Approach:**
  1. Build a page header with the Run title and selected-task status badge where a task is selected.
  2. Use a two-pane workspace at normal widths: selected-task inspector on the left, all-tasks ledger on the right. At 720×520 the panes stay side-by-side: the ledger takes one-third of the content width clamped to 220–280 px, the inspector takes the remainder, and both panes scroll independently.
  3. In the inspector, lead with the task title, task ID, status lamp, elapsed seconds when present, waiting-for-input warning, current-step/latest-output block, Stop task, Refresh, and run error. Remove the fixed 38 percent bar entirely.
  4. Keep Stop enabled only while running; keep Refresh always enabled when a service exists. Preserve cancel and refresh calls.
  5. Convert all-tasks rows from bordered boxes to ruled rows with active accent rail, task line, ID, and badge. Preserve click/Enter/Space selection and active selected state.
  6. Empty selected-task state uses a calm empty panel and tells the user to start a task on Command. Do not add a nonfunctional button.
  7. Keep the first selected task and latest output logic reading only `CoreService` and `Model.taskLine`.
  8. Add Run page scenes for no-selection, running, waiting-for-input, failed, cancelled, done, all-tasks, empty-ledger, and a 720×520 minimum-width variant; regenerate and inspect dark/light goldens. `blocked` is a receipt status, not a task badge state, and is not a Run scene.
- **Patterns to follow:** existing `Run.qml` service calls and `Model` usage; ruled-row accessibility from U2.
- **Test scenarios:**
  - Running task shows Running and elapsed seconds; no determinate progress bar exists in QML.
  - Waiting-for-input warning is visible when `info.waiting` is true.
  - Stop calls `cancelTask` with the selected task and is disabled for non-running tasks.
  - Refresh calls `refreshStatus`; run error is exposed as an alert.
  - Selecting a task from the ledger updates `service.selectedTask` on click, Enter, and Space.
  - No-task and no-tasks-in-ledger states both render their explanatory copy; cancelled tasks show the cancelled badge.
  - All Run scenes render both themes, including the 720×520 minimum-width workspace.
- **Verification:** page contract tests pass; no fixed progress fill remains; both panes remain usable at default and minimum width; Run goldens are regenerated and inspected in a Qt 6 environment.

### U4. Receipts master-detail workspace

- **Goal:** make receipt list scanning and receipt proof reading independent and legible.
- **Requirements:** R1, R6, R8, R9.
- **Dependencies:** U1, U2.
- **Files:** `apps/wisp-gui/pages/Receipts.qml`, `wisp/copy.py`, `apps/wisp-gui/lib/copy.js`, `tests/test_gui_app.py`, `tests/test_copy.py`, `tests/qml/harness/scenes.json`, `tests/qml/snapshots/dark/1x/`, `tests/qml/snapshots/light/1x/`.
- **Approach:**
  1. Put a fixed page header above a two-pane workspace: left receipt list, right selected receipt detail. Both panes scroll independently. At 720×520 the panes stay side-by-side: the list takes one-third of the content width clamped to 220–280 px and the detail takes the remainder.
  2. Keep the list actions and count at the top of the left pane so Refresh stays reachable. Convert receipt rows to ruled records with task, detail summary, turn ID, step count, and status badge. Keep the 100-row cap and active selection.
  3. Keep the detail pane hierarchy: task title, turn ID, status and proof badges, summary, evidence or failing-check callout, divider, trace steps. Make failing checks and evidence unmistakable with semantic tone and label.
  4. Convert trace steps from bordered boxes into a numbered ledger/timeline: index in the gutter, kind/name title, detail body, meta line with ms, snapshot, and timestamp. Render the gutter index from row position and change `stepTitle(step)` to return only the kind/name title (drop its `N. ` prefix) so the number appears once; keep `stepMeta` and step content intact.
  5. Show a list-loading line using a new `ui.receipts.loading.list` copy key while `!receiptsLoaded` and no list error exists; show `ui.receipts.loading` in the detail pane while `receiptLoading`. Add the key to `wisp/copy.py` and regenerate `apps/wisp-gui/lib/copy.js` with `scripts/assets/gen_copy.py`.
  6. Preserve empty, no-selection, list-error, detail-error, and no-steps states. Retry buttons remain wired to `loadReceipts`, `openReceipt`, and selected turn.
  7. Keep the existing `activate()` behavior: load receipts and reopen the selected receipt.
  8. Ensure the 720×520 minimum keeps a usable list and detail width; long IDs and details wrap or elide as before.
  9. Add Receipts scenes for completed, failed, unproven, missing trace, missing turn, empty, list-loading, detail-loading, no-selection, no-steps, list-error, detail-error, and a 720×520 minimum-width variant; regenerate and inspect dark/light goldens.
- **Patterns to follow:** existing model helpers (`receiptBadgeState`, `receiptStatusKey`, `receiptDetail`, `proofBadgeState`, `proofKey`); current accessible button roles.
- **Test scenarios:**
  - Completed receipt shows proof badge, evidence excerpt, and trace steps.
  - Failed and unproven receipts show failing-check/evidence tone and text distinctly.
  - Empty list, list error, detail error, no selection, and loading states each render their copy.
  - Selecting a receipt calls `openReceipt` on click, Enter, and Space.
  - Refresh and retry call the correct loaders without changing selection.
  - Long step detail and task title do not overflow the pane horizontally.
  - Trace step number appears once, in the gutter, not also in `stepTitle`.
  - List-loading and detail-loading lines render in their own panes; the new copy key exists in `copy.py` and generated `copy.js`.
  - All Receipts scenes, including the 720×520 variant, render in both themes.
- **Verification:** receipt scene goldens cover completed, failed, unproven, missing trace, missing turn, empty, loading, no-selection, no-steps, and errors; goldens are regenerated and inspected in a Qt 6 environment; detail remains readable in both themes.

### U5. Settings toolbar and ruled records

- **Goal:** keep settings searchable and operable while scrolling, and make edit state obvious.
- **Requirements:** R1, R7, R8, R9.
- **Dependencies:** U1, U2.
- **Files:** `apps/wisp-gui/pages/Settings.qml`, `tests/test_gui_app.py`, `tests/qml/harness/scenes.json`, `tests/qml/snapshots/dark/1x/`, `tests/qml/snapshots/light/1x/`.
- **Approach:**
  1. Use a page header followed by a fixed/real sticky toolbar containing the filter field, Reload action, and count/loading summary. The list below is the only vertically scrolling area.
  2. Convert setting rows to ruled records: key label in small muted mono, value field, Save action at right, and an inline changed/saving state. Dirty rows get a left accent rail and selection background; do not wrap every row in a bordered card.
  3. Keep draft/base sync, `changed`, `editDraft`, `save`, `reload`, `activate`, online gating, and all current text states.
  4. Make loading, empty, Saving, Saved, config error, offline, and no-match states visible near the toolbar as status bands, using `ui.set.loading`, `ui.set.empty`, and the existing saved/error/offline keys.
  5. Ensure long keys do not collide with the Save button; they elide or wrap within the row and remain accessible by name.
  6. Keep save-on-Enter and Save button behavior aligned.
  7. Add Settings scenes for loading, empty, loaded, dirty, saving, saved, error, offline, and no-match; regenerate and inspect dark/light goldens.
- **Patterns to follow:** existing draft state code in `Settings.qml`; field and button accessibility.
- **Test scenarios:**
  - Filtering matches by key and value and shows the no-match state when empty.
  - Editing a value marks the row dirty; Save enables only when online and changed.
  - Saving sets the Saving text, Saved confirmation, and error state through service properties.
  - Offline state disables Save and displays the offline warning.
  - Reload clears local drafts and calls config loading.
  - Long setting keys remain readable without covering Save.
  - All Settings scenes render both themes; the toolbar stays fixed while the list scrolls.
- **Verification:** settings page goldens cover loading/empty, loaded list, dirty row, saving, saved, error, offline, and no-match; goldens are regenerated and inspected in a Qt 6 environment; toolbar remains visible while list scrolls.

### U6. Cross-page state tests, snapshot audit, and design notes

- **Goal:** close the cross-page coverage gap so redesigned pages stay guarded by state tests, audit the page scenes added in U2–U5, and document how to maintain the Ember Ledger system.
- **Requirements:** R9, R10.
- **Dependencies:** U2, U3, U4, U5.
- **Files:** `tests/qml/harness/scenes.json` (audit only, unless a gap is found), `tests/test_gui_theme.py`, `tests/test_gui_app.py`, `tests/test_copy.py`, `docs/design/wisp-gui-ember-ledger.md` (or the nearest existing design-doc location).
- **Approach:**
  1. Audit the page scenes added in U2–U5 against R4–R7 and add any missing variant, scene, or fixture. Reuse explicit widths, settle times, and the existing `_fixture` style.
  2. Add static state-marker contract tests proving each page exposes its required state props and markers. Copy-key existence is already enforced by `tests/test_copy.py` `TestKeysExist`; do not duplicate that scanner.
  3. Add a guard that Run QML does not contain a fixed progress fraction or determinate progress fill.
  4. Write a short design note with the Ember Ledger thesis, token rules, component usage, state rules, and the exact snapshot regeneration command including the Qt 6 container/host caveat.
  5. Re-run snapshot update and check for every changed app component and page in dark and light at 1x, and inspect the rendered images for clipping, overlap, low contrast, and missing states before committing.
- **Patterns to follow:** `tests/qml/harness/scenes.json`, `tests/qml/harness/Snap.qml`, `scripts/ui/snap.py`, existing fixture `_fixture` override style.
- **Test scenarios:**
  - Every primary page has a scene pointing at the actual page QML.
  - Every page scene has dark and light 1x goldens, including 720×520 variants for Run and Receipts; the harness renders the same copy-bearing state as the test fixture.
  - New copy key `ui.receipts.loading.list` exists and `copy.js` matches `copy.py`.
  - Run source has no fixed progress geometry.
  - Design note includes the exact snapshot regeneration command and the Qt 6 caveat.
- **Verification:** `tests.test_gui_theme`, `tests.test_gui_app`, `tests.test_copy` pass; page snapshots render and are inspected in a Qt 6 environment; if no renderer can be made available, return a blocker and leave the render gate unmet.

---

## Verification Contract

Run from the repository root after implementation:

- `PYTHONPATH=tests python3 -m unittest tests.test_gui_theme tests.test_gui_app tests.test_copy`
- `python3 -m unittest discover -s tests` (or the repository’s established full unit command)
- `python3 scripts/ui/gen_theme.py --check`
- `python3 -m compileall wisp scripts tests` (if the repository uses it; at minimum run the Python tests that import changed scripts)
- `node` tests embedded in `tests/test_gui_app.py` (run automatically when Node is available)
- In a controlled Qt 6 QML environment (local, Linux container, or remote host) with harness dependencies: `python3 scripts/ui/snap.py update` for changed scenes, then `python3 scripts/ui/snap.py check`
- On Omarchy with Quickshell: launch `apps/wisp-gui/wisp-gui` in an isolated test session, inspect Command, Run, Receipts, and Settings in dark and light modes at default and minimum sizes, and capture screenshots. Never run a live desktop test unattended on the user’s active session.
- If `qmllint` or `qmlformat` is available, run it over `apps/wisp-gui` before shipping.

Quality gates:

- No hardcoded colour literals in app QML.
- No direct socket or filesystem access in pages.
- Existing `CoreService` method contract tests remain green.
- No fixed progress bar or fabricated percentage in Run.
- Both themes pass contrast checks.
- All changed snapshots exist in dark and light; the render gate runs in a Qt 6 environment rather than being waived.

---

## Definition of Done

- **U1:** tokens and generated Theme are updated; all five shared components use the new theme, API contracts remain intact, affected goldens are regenerated, and theme/component tests pass.
- **U2:** shell masthead, status lamp, offline strip, and Command page are redesigned; navigation, submit, clear, open-task, keyboard, and offline paths still work; Command has page snapshot coverage.
- **U3:** Run page has inspector plus task ledger; the invented progress bar is gone; running/waiting/error/empty/selection states work; page snapshot coverage exists.
- **U4:** Receipts is a master-detail workspace; proof/evidence/steps remain complete; all existing states and actions work; page snapshot coverage exists.
- **U5:** Settings has a fixed toolbar and ruled editable rows; filter, reload, dirty, save, saved, error, offline, and no-match states work; page snapshot coverage exists.
- **U6:** cross-page state tests pass, page snapshot coverage from U2–U5 is audited and complete, design notes are written, and snapshots are regenerated and inspected in a Qt 6 environment.
- **Global:** no out-of-scope surface changed; no behavior or protocol regression; all required checks are green; snapshots are regenerated and inspected; abandoned experiments are removed; the final handoff states the exact commands that ran and the actual renderer status.

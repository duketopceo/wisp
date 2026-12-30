# Wisp GUI: Ember Ledger

## Thesis

Ember Ledger treats the Wisp desktop app as a working instrument, not a card dashboard. Warm charcoal in dark mode and warm bone in light mode carry the surface hierarchy. One ember accent marks action, selection, and focus. Hairline rules separate records. Monospaced type gives the app an editorial, ledger-like rhythm.

The design applies to the Quickshell/QML desktop app only: shell, Command, Run, Receipts, Settings, and shared app components under `apps/wisp-gui`. The website, browser sidebar, frozen shell plugin, terminal UI, and legacy standalone settings window are out of scope.

## Token rules

- `apps/wisp-gui/theme/tokens.json` is the source of truth for colour, type, spacing, radius, and motion.
- `apps/wisp-gui/theme/Theme.qml` is generated. Edit `tokens.json`, then run `python3 scripts/ui/gen_theme.py`; never hand-edit `Theme.qml`.
- App QML must use `Theme.*` roles. Hex colour literals are forbidden in app QML, including comments. `"transparent"` is allowed.
- Roles: `canvas`, `surface`, `raised`, `ink`, `inkMuted`, `keyline`, `accent`, `accentInk`, `ok`, `fail`, `warn`, `info`, `focus`, `selection`, `overlay`.
- Contrast floors are enforced by `tests/test_gui_theme.py`: primary text at least 7:1 on `canvas`, `surface`, and `raised`; muted text and semantic state colours at least 4.5:1; button labels at least 4.5:1 on accent and danger fills.
- Type uses the `JetBrainsMono NF` family stack with `fontXs` 11 through `fontXxl` 36; body copy uses `fontMd` 14. Spacing uses the 4/8/12/16/24/32 scale. Motion stays in the 120-180 ms band.

Qt reference: [Text](https://doc.qt.io/qt-6/qml-qtquick-text.html), [Row](https://doc.qt.io/qt-6/qml-qtquick-layouts-row.html), [ScrollBar](https://doc.qt.io/qt-6/qml-qtquick-controls-scrollbar.html), [Qt Quick best practices](https://doc.qt.io/qt-6/qtquick-bestpractices.html).

## Component usage

- **WButton** has a 40 px minimum height. Kinds: `primary` for the single main action, `secondary` for supporting actions, `quiet` for low-emphasis text actions, and `danger` for destructive actions such as Stop. Disabled buttons dim to 42% opacity; every button keeps keyboard activation and a visible focus ring.
- **WField** has a 44 px frame with a muted caption above it. Captions wrap to two lines before eliding so long setting keys stay readable. The frame shows hover and focus borders and keeps the editable-text accessible role.
- **WBadge** renders a lamp dot plus a word on one line. It must never elide its label or rely on a parent-assigned width, because the label sizes the badge. All nine states keep distinct labels and semantic tones.
- **WCard** is a flat, hairline-bordered panel for exceptional states such as empty, error, loading, or selection prompts. It is not a default wrapper for every page section.
- **WTabBar** uses masthead tabs with active ink, muted inactive labels, a 2 px ember underline, and keyboard activation. It exposes `Accessible.PageTab` and reports the selected tab.
- Lists and detail panes use ruled rows with a left accent rail for the active row. Each page keeps its own scrolling region so headers, toolbars, and action rows stay reachable.

Reusable content sizing follows Qt's implicit sizing model. Wrapped labels set `wrapMode` and `maximumLineCount`; elide only as a fallback where the spec allows truncation. Rows that must remain clickable carry focus and keyboard handlers.

## State rules

### Shell

- 56 px masthead: ember mark and `WISP` wordmark left, tabs at x=112, core status lamp and word right.
- Offline strip is 48 px high with a semantic edge and keyboard-accessible **Retry** button calling `win.wakeCore()`. Copy distinguishes connecting (`Connecting to the Wisp core…`) from offline (`Core offline. Start wispd, then retry.`).
- Pages never open sockets. Only `CoreService.qml` owns the socket and protocol; pages read service properties and call service methods.
- Page copy comes from `root.tr(...)` or `root.sentence(...)`. Add new keys to `wisp/copy.py`, regenerate `apps/wisp-gui/lib/copy.js` with `scripts/assets/gen_copy.py`, and keep `tests/test_copy.py` green.

### Command

States: empty, ready, submitting, error, recent. One command band holds the task field, primary **Run task**, quiet **Clear**, and inline error. **Run task** is enabled only when a trimmed draft exists and the service is not submitting; submit-on-Enter follows the same path. Recent tasks are a ruled ledger limited to the first six tasks. Rows activate on click, Enter, and Space and emit the existing open-task signal.

### Run

States: no selection, running, waiting for input, failed, cancelled, done, all tasks, empty ledger. The page is an inspector plus a task ledger. The ledger is one third of the content width, clamped to 220-280 px, and both panes stay side by side at the 720x520 minimum.

- **Never draw a determinate progress bar or fixed percentage.** The old 38% fill was invented and is gone. Elapsed seconds come from `info.seconds` only; show them only when the service provides them.
- **Stop task** is enabled only while running and calls `service.cancelTask`. **Refresh** calls `service.refreshStatus` whenever a service exists.
- Waiting-for-input uses the warning tone and explicit copy. `runError` appears as an alert with the service message.
- The empty inspector tells the user to start a task on Command without adding a fake action.
- Static guards in `tests/test_gui_app.py` reject `ProgressBar`, `progress`, fixed fractions, and fixed-fraction fill geometry in `Run.qml`.

### Receipts

States: completed, failed, unproven, missing trace, missing turn, empty, list loading, detail loading, no selection, no steps, list error, detail error. The workspace is a fixed header above a side-by-side list and detail pane; both scroll independently. The list pane is one third width clamped to 220-280 px.

- List loading uses `ui.receipts.loading.list` while receipts have not loaded and no list error exists. Detail loading uses `ui.receipts.loading` while a receipt request is pending.
- The list keeps the 100-row cap and shows task, summary, turn ID, step count, and status badge. Meta wraps instead of hiding the turn ID at narrow widths.
- Detail shows task title, turn ID, status and proof badges, summary, evidence or failing-check callout, divider, then trace steps.
- Trace steps are a numbered ledger. The gutter index comes from row position; `stepTitle` returns only kind and name so the index appears once.
- The no-selection prompt appears only when receipts exist and no receipt is selected. Empty, list error, and detail error states keep their own copy and retry actions.
- Status tone: failed or limit uses `Theme.fail`; unproven or blocked uses `Theme.warn`; proven uses `Theme.ok`. Evidence and failing checks keep distinct labels, not colour alone.

### Settings

States: loading, empty, loaded, dirty, saving, saved, error, offline, no match, long key. A fixed toolbar holds search, **Reload**, and the visible/total count; only the ruled settings list scrolls.

- Rows stack a wrapped key label, then a value field with **Save** at right. Long keys wrap to two lines and never cover Save.
- Dirty rows get a selection background and left accent rail plus inline `Unsaved change`. Save is enabled only when online, changed, and not already saving; save-on-Enter uses the same path.
- Saving shows both a status band and `Saving…` on the active row. Saved confirmation, config error, offline warning, loading band, empty state, and no-match state render near the toolbar.
- `syncDrafts` preserves user drafts and applies saved values. Reload clears local drafts and calls the config loader. Offline disables Save.

## Snapshot maintenance

Snapshots are rendered in a Qt 6 offscreen QML environment. This branch was rendered in a local `wisp-qt6` container: Debian bookworm arm64 with Qt 6 at `/usr/lib/qt6/bin/qml`, Python 3, and Pillow. The macOS host had no Qt 6 QML binary, so do not use it as the renderer.

Exact regeneration command used for a page scene:

```sh
docker run --rm -v "$PWD":"$PWD" -w "$PWD" -e WISP_QML=/usr/lib/qt6/bin/qml wisp-qt6 \
  python3 scripts/ui/snap.py update --only /Command
```

Then check the rendered goldens:

```sh
docker run --rm -v "$PWD":"$PWD" -w "$PWD" -e WISP_QML=/usr/lib/qt6/bin/qml wisp-qt6 \
  python3 scripts/ui/snap.py check --only /Command
```

On a host with Qt 6 QML installed, use the host binary instead of Docker:

```sh
WISP_QML=/path/to/qml6 python3 scripts/ui/snap.py update --only /Command
WISP_QML=/path/to/qml6 python3 scripts/ui/snap.py check --only /Command
```

**Qt 6 container caveat:** `snap.py --only` matches substrings. `--only /Run` also matches shell-plugin `RunCard` scenes, and `--only /Settings` can reach legacy Quickshell settings scenes. Those scenes require Quickshell APIs (for example `Icon.preferredRendererType`) that are absent from a plain Qt 6 container, so the renderer fails on them. Use exact app prefixes instead: `/Command`, `/Run__`, `/RunMinimum`, `/Receipts`, `/ReceiptsMinimum`, `/Settings__`, `/SettingsMinimum`, and `/W` for app components. Run full snapshot checks in an environment that provides Quickshell for shell-plugin scenes.

Goldens exist for dark and light at 1x. Minimum-size goldens are 720x520 plus the harness's 10 px padding on each side, so their PNG dimensions are 740x540. `tests/test_gui_theme.py` audits scene sources, declared widths/heights, required variants, and golden dimensions for every primary page scene. Visual inspection must still check clipping, overlap, low contrast, and missing states; a green pixel diff is not proof of legibility.

Related repository notes:
- [Snapshot goldens do not catch wrong copy](https://github.com/duketopceo/wisp/blob/master/docs/solutions/test-failures/snapshot-goldens-do-not-catch-wrong-copy.md)
- [Snapshot golden collapses without default width](https://github.com/duketopceo/wisp/blob/master/docs/solutions/test-failures/snapshot-golden-collapses-without-default-width.md)
- [Replay and scenario tests fail when a person uses the desktop](https://github.com/duketopceo/wisp/blob/master/docs/solutions/test-failures/replay-and-scenario-tests-fail-when-a-person-uses-the-desktop.md)

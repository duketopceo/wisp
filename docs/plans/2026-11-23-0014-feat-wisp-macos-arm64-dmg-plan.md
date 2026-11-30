---
title: Wisp macOS arm64 DMG Release - Plan
type: feat
date: 2026-11-23
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
status: "implemented (U1-U6 merged in #426; release fixes #447, #449; no release has published a .dmg yet, and signing and notarization are owner gates)"
---

# Wisp macOS arm64 DMG Release - Plan

## Goal Capsule

- **Objective:** a supported macOS release: first artifact is an Apple Silicon (arm64) `.dmg`, built and validated in CI, published with a versioned name and SHA-256.
- **Means:** verify and finish the experimental macOS seams, package `wispd` + Python as arm64, build a notarized DMG, add an arm64 matrix entry to the release workflow, flip `docs/MACOS.md` from experimental to supported.
- **Authority:** this plan; `docs/ROADMAP.md` ("Not doing" L171 — remove the full-mac-port exclusion); `docs/MACOS.md`; v1 gates in `ROADMAP.md` stay satisfied before this branch lands.
- **End goal:** `.dmg`. Homebrew cask is a post-v1 follow-up (convenience, not the first release).
- **Stop conditions:**
  - a unit breaks an already-supported Linux path (the `WISP_OS=macos` contract stays separate);
  - a packaging step needs a Developer ID identity the owner does not hold — stop and ask, no forged/unsigned fallback;
  - the Omarchy v1 gates are red — mac work resumes only after stable v1.

## Research input (Perplexity, 2026-11-23)

External research was done first with `tools.perplexity.perplexity_research` on: "Apple Silicon macOS DMG packaging for a Linux voice-companion app (Python `wispd` + Quickshell/QML shell plugin + Rust daemon)". Key facts (all cloud-sourced, treat as hypotheses to verify):

| Topic | Key facts (citations) |
|---|---|
| Portability | Quickshell targets Wayland/X11; macOS is not a drop-in host. Replace compositor-specific APIs with Qt Quick/native UI [web:7, 14]. |
| Apple Silicon CI | Use a native GitHub Actions `macos-15` runner; assert `uname -m` is `arm64`; Cryptomator's `mac-dmg.yml` is the in-repo pattern [web:17, 21, 121–124]. |
| Bundling | PyInstaller `--target-arch arm64`; `file`, `lipo -info`, `otool -L` checks; Qt frontend needs `macdeployqt -qmldir`; SoX must be bundled or documented as a prerequisite [web:151–158, 166]. |
| Signing/notarization | Sign inside-out: executables/libs/plugins → app; Developer ID Application, secure timestamp, hardened runtime; then UDZO DMG → `codesign` → `xcrun notarytool submit --wait` → `xcrun stapler staple`. A standalone CLI cannot be stapled — staple the DMG. Avoid `codesign --deep` [web:211, 31–35, 213, 56–57, 2–4]. |
| Daemon/permissions | Prefer a per-user GUI-session agent (SMAppService, macOS 13+). On macOS 13+ users grant Screen Recording/Accessibility/Microphone perms for the org. Live perm tests run on a maintained Mac only — CI asserts determinism, not granted perms [web:91, 95, 136, 144–145, 63, 235]. |
| DMG vs cask | Publish a versioned DMG + SHA-256 after stapling; cask can reference the upstream artifact (VS Code cask pattern); cask has no `zap` required, cleanup is optional [web:56, 208, 196, 199]. |
| Icon | Master is 1024×1024, not 960; square layered artwork, system applies the rounded mask. Build an `.icns` from an `.iconset` via `iconutil` [web:77, 76, 106]. |
| Tests | Deterministic pytest everywhere (`CliRunner`, temp dirs, `pytest-subprocess`/mocks for `osascript`, `screencapture`, `sox`); assert args, output, missing tools, denials, timeouts, exit codes [web:62, 167, 65]. |
| Release validation | Verify signatures: `codesign --verify --deep --strict` and `xcrun stapler validate`; install a quarantined download on a clean Mac/VM.apple.com/runner-images/issues/8951][4](https://github.com/ethanzhoujie/zeta-lab/blob/main/reports/weekly-arxiv-digest-20260227.md#120260227---ethanzhoujie-zeta-lab) |

## Scope boundaries

- **In scope:** make the macOS seams a supported release on the first release artifact (`.dmg`); arm64 only (no x86); no Homebrew cask (follow-up); no full-mac feature port (already out of v1 — ROADMAP L171).
- **Out of scope:** Windows; notarized `.pkg` (doc as future); update/rollback smoke on Mac (Linux `wispd update` covers verification only); new features.

## Sequencing (stacked, one PR per unit, each green)

1. **U1 — Seam verification** (`wisp/platform.py`, `wisp/ipc.py`, `rs/wispd/src/platform.rs`): review macOS paths; add `tests/test_platform.py` macOS cases; update `docs/MACOS.md` "Validation still required" → "deterministic only, live gates pending on a maintained Mac" [link existing test entry points].
2. **U2 — Arm64 build & packaging:** `pyinstaller --target-arch arm64` entry or Cython-free bundle of `wispd` + `shells/`; `scripts/package_mac.sh` steps with `file`/`lipo`/`otool` asserts; icon 1024×1024 → `.icns` (see U5).
3. **U3 — DMG + sign + notarize:** `create-dmg` or `macdeployqt`-aware DMG build; inside-out `codesign`; `notarytool submit --wait`; `staple`; `codesign --verify --deep --strict` + `stapler validate` asserts; quarantined-download receipt script (opt-in).
4. **U4 — CI:** add `macos-15` arm64 entry to `.github/workflows/release.yml`; assert `uname -m == arm64`; make the macOS job deterministic (mock external calls where possible); deterministic workflow checks (yaml parse + expected job/os matrix).
5. **U5 — Icon + branding:** 1024×1024 source, `.icns` generation tests (sizes, `iconutil` presence), `Info.plist` keys the researchers listed.
6. **U6 — Docs/repo state:** flip `docs/MACOS.md` ("supported release, arm64"); update ROADMAP ("Not doing" L171 — mac port now in plan), note first-release status in `CHANGELOG.md`; final tag `vX.Y.Z` when v1 gates are green.

## Test scenarios (deterministic, pytest; listed per unit)

- **U1:** macOS `screencapture`/`osascript`/`sox`/`say` command builders return expected argv (mock subprocess); permission probes degrade gracefully; `WISP_OS=macos` command-construction contract (existing) stays green.
- **U2:** packaging script: `wispd --version` runs inside the built bundle; `file`/`lipo -info`/`otool -L` outputs contain `arm64` (assert); DMG contains expected top-level `Wisp.app` and `wispd`; bundle has no stale `.pyc` (repo convention `PYTHONDONTWRITEBYTECODE=1`, `CARGO_INCREMENTAL=0`).
- **U3:** codesign script: every nested executable is signed before the app (assert via `codesign -dv --entitlements -` on each); `codesign --verify --deep --strict` exit 0; `stapler staple` receipt exists; no `--deep` sign (grep assert).
- **U4:** workflow parses; matrix includes `{os: macos-15, target: aarch64-apple-darwin}` (or equivalent arm64 runner); macOS job steps reference `uname -m` assertion; `release.yml` Linux jobs unchanged.
- **U5:** `iconutil` output sizes include 1024/512/256 (from `.iconset`); plist keys present via `plutil -lint` + grep.

## Dependencies

- Developer ID certificates (Application + Installer) — owner gates.
- `codesign`/`notarytool` run on a maintained Mac; GitHub `macos-15` runner works, macOS runner images track v14 retirement, use 15+ [web:17, 63].
- `scripts/plugin_mirror.py` (Omarchy plugin validate parity) for the future Omarchy-mac story — not in v1.

## Risks and mitigations

1. **Signing/notarization gate blocks the first release.** Mitigation: stop and report per Stop conditions; do not ship unsigned/staple-less as "done".
2. **Port slips if macOS seam tests fail.** Mitigation: stop at U1 and re-plan; the plan is stacked, later units don't start without U1–U2 green.
3. **Arm64 assert flaky (`lipo` unavailable).** Use `python3 -m lipo`? No — assert via `codesign`/`lipo` presence check with clear failure, or `otool -f` on the fat header; keep CI honest per research.
4. **Users report missing Screen Recording etc. on macOS 13+** — opt-in permissioned GUI session for live checks [web:63, 235].

## Handoff state

- Branch: `feat/mac-dmg` (created at execution).
- End goal: arm64 `.dmg` on the release workflow, signed + notarized, quarantined-download verified.
- Backlog (post-v1, not in this plan): Homebrew cask; macOS trainer/feature parity; dark-mode polish.

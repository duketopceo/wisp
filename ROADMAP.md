# Wisp Roadmap

State: **v1.0.0-rc.4 is the latest published prerelease (2026-11-30; rc.3 was 2026-11-09, rc.2 2026-10-30); stable v1.0 remains a verification milestone.** rc.4 ships Linux archives and the Omarchy plugin; it has no macOS `.dmg`, because the new `mac-dmg` job failed and the release did not wait for it (fixed in #447 and #449). `v1.0.0-rc.5` is tagged at #449; its release run had not published when this was written. GitHub's "Latest" release is still v0.9.0 because the rcs are prereleases. `pyproject.toml` and `wisp/__init__.py` say 1.0.0. Unified alignment, release completion, dev tuning, app skills and platform probe seams merged in #259 (tagged `v1.0.0-rc.1`); release and install fixes followed in #262 (tagged `v1.0.0-rc.2`), #263 and #264. The gauntlet, the isolated session and the default-brain change landed after rc.2 (#273-#305).
Last updated: 2026-11-29 (read from `master` after #449). Merged since the 2026-11-15 sync (#390-#449): the one-surface plan in full (`docs/plans/2026-11-23-0145-feat-wisp-one-surface-plan.md`, U1-U7 in #422-#425 and #427-#431), which superseded units U6-U8 of the UI overhaul plan, and its follow-ups (#432, #433, #443, #444); the v1-gate close-the-gap plan in full (`docs/plans/2026-11-27-0317-feat-wisp-v1-gate-close-the-gap-plan.md`: U1 refusals #442, U2 screenshot time #445, U3 label walk #448); the macOS arm64 DMG release job (#426, fixed in #447 and #449); UI overhaul U3-U5 (#410, #411, #420); and the fixes listed under "Shipped 2026-11-15 to 2026-11-29". Owner gates from those plans are still open; see "Next, in order" and the v1.0 gate. Direction of record: `docs/plans/2026-11-08-1607-feat-wisp-linux-companion-rescope-plan.md`; the companion core (`docs/plans/2026-11-08-1749-feat-wisp-companion-core-plan.md`) merged in #349 and shipped in `v1.0.0-rc.3`. Area plans for 3+4, 5+7+8 and 6+11 are `docs/plans/2026-11-14-0100-feat-dictation-voice-uplift-plan.md`, `docs/plans/2026-11-14-0100-feat-agents-memory-home-plan.md` and `docs/plans/2026-11-14-0100-feat-connectors-proxy-bundle-plan.md`, sequenced by the consolidated roadmap plan `docs/plans/2026-11-14-0200-feat-wisp-full-roadmap-plan.md`. The framing/security plan `docs/plans/2026-11-13-2336-feat-wisp-framing-and-job-memory-plan.md` shipped in #387. Earlier plans of record (`docs/plans/2026-10-30-001-feat-wisp-unified-alignment-and-polish-plan.md`, `docs/plans/2026-11-07-1500-feat-wisp-v2-computer-use-plan.md`) stay valid for the units they still own. This is the only roadmap; `docs/ROADMAP.md` points here.

## Product target

The Linux voice companion for any window and any user. Hold a key or double-tap Control, ask about whatever window you are in, and Wisp answers aloud from that window's text while pointing and drawing by hand on the right monitor. It teaches multi-step tasks in the apps people use, writes dictation that fits what is on screen, and runs background agents whose results come back as files. It works on a stock install with an OpenRouter key and a microphone. HeyClicky (macOS and Windows) is the reference for where things go and how they behave; Wisp keeps its own look. Autonomous clicking stays, and it comes last.

Fixed decisions:

- OpenRouter is the required engine: the brain, vision and routing go through it, starting with the first-party OpenRouter SDK. An Ollama brain is an optional config. Coding-agent runtimes (OpenCode by default; Codex and Claude Code optional) run on top.
- Linux first; macOS next. The core targets Hyprland desktops, Omarchy or not; other Linux desktops follow. Omarchy ships as a plugin.
- No personal information in the repository beyond the copyright holder in `LICENSE`.
- Clicking for the user comes after the companion, dictation, voice, agents and connectors.
- One end-to-end eval (`wispd eval`) is the v1 gate.
- The Rust core in `rs/` is frozen.
- No decision model on the routing path: turns go to the act loop, with the regex fast path (`[brain] fast_path`) in front. Phase 5 is done in `wisp/`: the Jev router, `route.decide`, the clarify prompt and `JEV_QUESTIONS` are gone (#259), the replay harness no longer pins `router = jev` (#261), and a stored `router = "jev"` or unknown value reads as `act`. The replay harness keeps a Jev fake only as a tripwire, so a stray hop to the retired endpoint fails the fixture.

## Areas and order

Each area gets its own brainstorm and plan, then lands as separate PRs with tests planned up front. "Lean HC" means following HeyClicky's placement and behavior with Wisp's own look.

| # | Area | What it delivers | Stance vs HeyClicky | Plan |
|---|---|---|---|---|
| 1 | Companion core | Double-Control typed composer; lean cursor buddy; hand-drawn ink; answers from window text (accessibility text, then OCR, then screenshot); follows the focused monitor; tested circle-to-ask; walkthroughs that complete on evidence (15 steps); app skills from 17 to about 89 (Linux and web first) | Lean HC, combined with Wisp's walkthroughs | `docs/plans/2026-11-08-1749-feat-wisp-companion-core-plan.md` |
| 2 | Hygiene and defaults | Personal-info scrub with a CI guard; stock install with an OpenRouter key and a microphone; local speech by default | Wisp's own | `docs/plans/2026-11-08-1607-feat-wisp-linux-companion-rescope-plan.md` (U2-U4) |
| 3 | Dictation | Keep Wisp's dictation, add what HeyClicky does better; screen-aware compose reads the focused window | Full HC for screen-aware compose | `docs/plans/2026-11-14-0100-feat-dictation-voice-uplift-plan.md` |
| 4 | Voice | A new talk-back voice; the current one is not good enough | Better than HC's bar | `docs/plans/2026-11-14-0100-feat-dictation-voice-uplift-plan.md` |
| 5 | Agents | Named persistent agents with faces, named after classical literature; progress cards with files and Retry on a typed thread/turn/item event model; routines and a suggested feed with Do it / Adjust / No; fail-closed permissions that never buy, send or delete without asking | Lean HC, Wisp's style | `docs/plans/2026-11-14-0100-feat-agents-memory-home-plan.md` |
| 6 | Connectors | A built-in app catalog plus custom MCP servers | 100% | `docs/plans/2026-11-14-0100-feat-connectors-proxy-bundle-plan.md` |
| 7 | Memory | A full memory system | Own design informed by HC's profile notes | `docs/plans/2026-11-14-0100-feat-agents-memory-home-plan.md` |
| 8 | Home screen | Chats and agents in one home; notch placement; full notch integration on Omarchy | HC's placement, Wisp's look | `docs/plans/2026-11-14-0100-feat-agents-memory-home-plan.md` |
| 9 | Engine | First-party OpenRouter SDK; optional Ollama; coding runtimes on top; then macOS | Wisp's own | to brainstorm |
| 10 | Clicking | Grounding, click rule, verify-after-act, recovery | Lean HC plus Wisp's work | `docs/plans/2026-11-07-1500-feat-wisp-v2-computer-use-plan.md` (U1, U2, U4-U6) |
| 11 | Paid bundle | Optional Wisp-issued key through a proxy, alongside bring-your-own-key | Like HC's proxy, optional | `docs/plans/2026-11-14-0100-feat-connectors-proxy-bundle-plan.md` (spec first; no billing until eval gate passes) |

Stretch goals: live step-by-step diagrams beside answers, an interview-based agent setup, other Linux desktops (wlroots, then GNOME and KDE, then X11), and a warm "getting ready" state.

Quality stays measured: `wispd eval`, replay fixtures and the gauntlet, extended with generic answer-and-point cases.

## Shipped

1. OpenRouter-only defaults and the act router (#139).
2. Agent safety and routines: IPC read/mutate split, truthful task outcomes, CLI and voice-taught routines (#141).
3. Linux-only code, CI and releases at that milestone (#143); experimental probe seams in PR #259 do not change the supported release target.
4. Training stack removed; `wispd eval` added (#144).
5. Phase 6 · Hosted install: Groq speech-to-text default, onboarding asks for keys, `wispd install --ref` (#146).
6. Phase 7, first surfaces: Clacky-style cursor buddy (#148, #149), points fire as their sentence starts playing (#150), rings, arrows and highlights drawn on screen (#152, R5 and R6).

7. Phase 7, the rest: sensitive-window skip (#158), per-app chat history, barge-in and streaming speech-to-text (#160–#162, R8), spoken walkthroughs with label-first snapping (#163, R7).
8. Phase 8 · Agent hardening: Wisp-held credentials scrubbed from spawned agents (#155, R11).
9. Beat-competitors plan (`docs/plans/2026-10-27-feat-wisp-beat-competitors-plan.md`), B1–B34 except B3 and B31 (#164–#204): latency gate, earlier first sentence, hand-drawn ink, image cards, walkthrough lessons, scribble to ask, voice speed, document context, named helpers, plan preview, install and trust pages, multilingual turns, dictation safety net, sharing, capture checks, one-instance daemon, self-answers, starter pack, hands-free mode, and a capped trial brain (off).

10. Bar, ratings, Dev tab and voice (phases A to D, `docs/plans/2026-10-28-2233-feat-bar-feedback-devtab-voice-plan.md`):
   - **A, one-tap ratings (#238):** every turn's decision line carries its turn id, so a rating lands on the turn it was given for. The answer card has thumb buttons, and **Super+Alt+D** rates the last finished turn wrong and opens a one-line note.
   - **B, bar status pill (#246):** the bar pill names the state in a word with its own glyph, and a finished turn shows an 8 second rating window.
   - **C, Dev tab (#247):** `wispd dev turns` and a local-only fifth Panel tab (`[dev] panel = true`, off by default) show the v1 gate tally, recent turns with per-stage time and the top misses.
   - **D, talk-back (#244):** answers are spoken through Groq Orpheus when a Groq key resolves, with espeak as the fallback, and `wispd doctor` gains a voice section.
   - **Also:** the test suite no longer reads the live desktop (#245), dead helpers and imports are gone (#248), and the no-daemon trigger fallback now records privately like the daemon: umask 077, private folders, one shared setup (#250).

11. Live background agents over ACP (#241, `docs/plans/2026-10-28-2249-feat-wisp-acp-agents-plan.md`): OpenCode helpers run as long-lived ACP sessions through pinned, SHA-256-verified ori and OpenCode 2.x in a private Wisp-owned OpenCode home, with live progress, spoken asks for risky steps within a fail-closed policy, follow-ups, cancel, Wisp tools and memory over an MCP bridge, and onboarding that installs the runtime and stores the OpenRouter key without omaseal. The agent now asks before running tests after it wrote executable files (#265).
12. Verified install and update (#256, `docs/plans/2026-10-29-2302-feat-verified-install-update-plan.md`): a shared preflight for install, update and doctor; `wispd update` backs up, verifies every installed file against the release and records its tag; `--rollback` keeps user edits and restores failed updates. First-run readiness is validated end to end (#264).
13. Hardening on 2026-10-30: spoken replies, typed answers, notes, agent tasks and dictated text stay off the command line (#252, #253, #255); model and daemon text render as plain text in the Panel (#254); a stale cua socket falls back and media keys go through Omarchy's own controls (#257); Esc while the talk key is held ends the capture and the scribble pad lets go (#258).
14. Phase 5, PR 1 of 2 (#261, `docs/plans/2026-10-30-1200-refactor-remove-jev-router-plan.md`): replay fixtures no longer script Jev implicitly; 36 run on the act router and 7 answer-lane fixtures pin `router = chat`.

Also: CI flake root causes (#142), "open my email" opens Gmail when the mail handler is a browser (#147), Argus pinned at c701b2a (#151), act no longer ends a run on a narrated next step without a tool call (#153). Voice polish leftovers (B8b): captions toggle, mic failover, muted speaker keeps the answer on the clipboard, and no announcements on calls. Watchable browser lane (B14): an extension pairs with a code and works in a tab group in your own browser, off by default.  3D parts (B13): an answer can carry one small allow-listed glTF model whose parts you click to ask about.

## Shipped 2026-10-31 to 2026-11-02

Merged after rc.2: #273, #274 and #283-#305. It shipped in the `v1.0.0-rc.3` prerelease.

1. **Phase 5 PR 2 (#284):** the Jev router is gone from `wisp/`: `route.decide`, the `router = jev` branch, the clarify prompt, `JEV_QUESTIONS` and the Jev-pinned fixtures. Phase 5 is done.
2. **Reply language (#286, TLY-448):** the act loop applies `lang.reply_rule`, so a non-English turn on the default router is told to reply in that language. The `lang_*` fixtures no longer pin `router = chat`.
3. **Default brain (#299):** `openrouter:google/gemini-2.5-flash`, and gpt-4.1-mini is priced. The owner's fallback is openai/gpt-4.1-mini, but the shipped `[brain] fallback` stays empty.
4. **Gauntlet v1** (`docs/plans/2026-11-01-0008-feat-wisp-gauntlet-v1-plan.md`; #290, #291, #297, #300-#305): a gauntlet mode in dev runs, a driver and a case battery. Cases run per session, a skip has a reason, wisp's own policy blocks are removed from gauntlet runs, and wisp's own overlay is not counted as a layer over the click. Results are in `docs/research/2026-11-02-gauntlet-reruns.md`, run on gemini-2.5-flash. Both arms scored 7/12 on the tuning cases. Held-out was 5/7 on clean master, then 4/7 and 2/7 after the click guard. The gauntlet is a diagnostic proxy, not the v1 gate.
5. **Isolated Hyprland session (#295):** a separate session with instance-scoped input, so gauntlet and probe runs do not touch the owner's desktop. It is also U1-U3 of the grounding post-training plan.
6. **Click grounding (#292, #298):** clicks land where aimed on mixed-scale layouts, and fractional or loosely labelled point replies are accepted.
7. **Hermetic tests (#296, #304):** host-env tests and refreshed snapshot goldens, then a hermetic environment for the whole suite.
8. **Settings window, step one (#288):** type scale and settings schema metadata (UI overhaul PR 1 of 7).
9. **Terminal output and TUI (#276-#279):** a shared output core, `wispd doctor` leads with the verdict, the onboarding checklist and installer step output. PRs 1 to 5 of 9.
10. **Site and brand:** a playable desktop with drawings (#273), the `/light/` preview (#274) and its real-time orb (#283, #285), and the flame 3D asset (#293). The site flame hero, #306, is open with changes requested.
11. **Docs and plans:** safety-gate, RC update and CI findings from the master review (#281), multi-OS prep notes, parked (#282), the UI overhaul plan (#287), the grounding post-training plan (#294), and the stable-release gate restored (#289).

## Shipped in #259 (v1.0.0-rc.1) and the RC2 follow-ups

Merged 2026-10-30. The descriptions below were written while #259 was open and are kept as its record; where they say "not verified" or "needs live evaluation", that is still true. RC2 added checksums for the two native attestation sidecars (#262) and the site's guided RC2 install and onboarding (#263).

1. Unified Alignment & Polish (`docs/plans/2026-10-30-001-feat-wisp-unified-alignment-and-polish-plan.md`, #259):
    - **U1, single-shot VLM grounding (`wisp/grounding.py`):** added a `"vlm"` provider and an aspect-matched VLM attempt inside the existing `"jev"` candidate before legacy pointing fallback. The configured provider chain remains `"control,a11y,uitars,jev"`; actual pointing quality and latency still need live evaluation.
    - **U2, pointer `auto` driving (`wisp/stage_execute.py`, `wisp/tools/system.py`, `wisp/realinput.py`):** `auto` can use a live injection backend. Unconfigured act turns use a temporary `auto` overlay only when a backend exists; explicit modes, including persisted `guide`, are preserved. This is not a permanent default/config rewrite or proof of live cursor behavior.
    - **U3, deictic routing & OpenCode CWD inference (`wisp/route.py`, `wisp/agents.py`, `wisp/stage_route.py`):** screen/error/debug questions (`"tell me what this does"`, `"what's wrong here"`, `"debug this"`) bypass blind fast-path text answers and attach live screen context; background OpenCode tasks infer the active git repo from the focused window title or prompt.
    - **U4, web service aliases & tab-first launch (`wisp/tools/desktop.py`, `wisp/config.py`):** natural spoken targets (`"check my email"`, `"go to my Stripe"`, `"go to my Linear"`, `"GitHub"`, `"Notion"`, `"Slack"`) switch to an already-open browser tab first or open the configured service URL.
    - **U5, sensitive web surface T2 gating (`wisp/policy.py`):** mutating actions (`click`, `type_text`, `fill`, `key`, `post_send`) on financial/admin surfaces (`stripe`, `robinhood`, `plaid`, `mercury`, `brex`, `wise`, `paypal`, `coinbase`, `ibkr`) promote to T2 confirmation even when `autonomy = "autonomous"`.
    - **U6, QML pill & notch HUD continuity (`shell-plugin/lib/companion.js`):** listening pill stays visible across `listening`, `transcribing`, `deciding`, `acting`, `speaking`, and `awaiting_choice`, handing off cleanly to `Bubble.qml` (parked top-center under the Omarchy bar) when a confirmation card or spoken answer arrives.
    - **U7, configured model order & provider routing (`wisp/acp_runtime.py`, `wisp/config.py`, `wisp/brain.py`):** the OpenCode ACP candidate list starts with `openrouter/particle-ai/particle-1`, ahead of `deepseek-v4-flash`; `brain.py` accepts optional `provider_order` / `provider_sort`. Alias availability, billing and live provider quality are not verified by configuration or unit tests.
    - **U8, multi-browser profile (`Personal` vs `Work`) & tab intelligence (`wisp/tools/desktop.py`, `wisp/context.py`, `wisp/act.py`):** `tab()` and `launch()` detect `Personal` vs `Work` from the utterance (`"for work"`, `"on personal"`) or fall back to the currently focused browser window's profile, scan all active CDP ports, and inject `profile=personal|work` into `[focus]`.
    - **U9, talkback confirmation & Settings voice controls (`wisp/stage_speak.py`, `wisp/settings_schema.py`, `wisp/copy.py`):** direct tool actions (`SWITCHED tab`, `OPENED`, `LAUNCHED`, `FOCUSED`, `WORKSPACE`) now speak concise confirmations aloud and render clean human copy in the bubble; `voice.enabled`, `voice.tts_voice`, and `voice.captions` are editable directly in the Panel Settings tab.
    - **U10, Omarchy Quickshell Settings & StatusLine UX (`shell-plugin/components/SettingsTab.qml`, `shell-plugin/components/StatusLine.qml`):** grouped Panel Settings into clean surface cards (`voice and talkback`, `dictation`, `pointer` + `agent`, `cua safety`, `budget`, `connectors`) with `on`/`off` toggle labels, and added a quick `talk`/`stop` chip to `StatusLine`.

- **Dev tuning mode & per-model timing (PR #259):** `wispd dev on`, `wispd dev off`, `wispd dev run`, `wispd dev runs`, and `wispd dev review` use task lists (`docs/dev-tasks/starter.txt`), a judge, A/B arms, and drift flags. The upstream #260 safety follow-up is included on this branch. Streaming content can measure first-token time; complete-response calls report TTFT unavailable and total latency separately. These are instruments for future runs, not new live benchmark results.
- **App skill ingestion, provenance & live `[app_skill]` injection** — `scripts/skill_distill.py` (`--ingest`, `--from-routines`, `--backfill-routing`, `--validate`), provenance-checked frontmatter (`source`, `app_classes`, `url_hosts`, `asks`), `codebase-graph` + `graphify` seed skills, and automatic `[app_skill]` prompt injection in `context.snapshot("full")` and `memory.context_block()`.
- **Experimental macOS & Windows telemetry/action probe seams (PR #259)** — Linux (Omarchy/Hyprland) remains the primary supported desktop. `wisp/platform.py` and `wisp/ipc.py` add macOS (`screencapture`, `osascript`, `sox`/`ffmpeg`, `say`) and Windows (`CopyFromScreen`, `user32.dll`, TCP loopback IPC) probe adapters, mirroring `rs/wispd/src/platform.rs`. These seams are not proof of a verified full pipeline, packaged companion, or supported cross-OS release.
- **U14–U18 delivery completion (PR #259):** media/capture cleanup regressions, an optional self-hosted Three.js illustration in `site-3d/`, explicit confirmation/reset/motion controls, deterministic builds, browser fixtures, and documentation checks. The no-script `site/` build remains independent. A private preview is not activation of `wisp.observer`; Linux media, QML, model-backed tasks and fresh-box checks still require real-device receipts.
- **Release-completion work in progress:** complete extracted-archive installs, versioned one-line bootstrap, onboarding and attributable plugin/unit recovery; element-backed click provenance and an honest accuracy-data importer; a public growth snapshot and an opt-in local weekly recap. Completion requires integrated tests and independent source review, not only implementation reports.

## Shipped 2026-11-15

- **Framing and job memory (#387):** every surface of outside text is fenced as data, both prompts state the rule and the selection order, an unnamed run gets one scratch root, a run's close record carries what it learned, and `WORK.md` indexes runs (`wispd task list --grep`). This was planned for after v1 and landed early.
- **Skills (#388):** delete is reversible for 60 days, a skill's `requires_bin` is checked when it loads (not only at install), staged seeds carry a version so unmodified seeds refresh, and an always-human list.
- **Look again before reporting done (#389):** the gauntlet's four 0/3 cases (files-new-folder, files-rename, terminal-make-dir, browser-follow-contact) were false successes, not refusals: the model judged "done" from the screenshot taken before its own last key, typing or click. A done claim on an unobserved screen now gets one fresh screenshot to confirm or correct; an empty model reply stalls instead of reporting success; `STALLED` counts as a failure everywhere. Write-up: `docs/solutions/logic-errors/act-loop-done-claims-judged-from-a-stale-screenshot.md`.

## Shipped 2026-11-15 to 2026-11-29

Merged after #389 (#390-#449); everything through #446 is in the `v1.0.0-rc.4` prerelease, and #445, #447, #448 and #449 are newer than it.

1. **One surface (`docs/plans/2026-11-23-0145-feat-wisp-one-surface-plan.md`, complete):** one status model for every surface (U1, #422); a scrolling Panel with a Quick tab (U2, #424); Status and management pages in the settings window, and the separate console retired (U3, #425); one type scale on the bar, overlay, Panel and settings window, following the desktop text size (U4, #428-#430); one mark and no unused assets (U5, #431); an embed contract so other bars show Wisp's words (U6, #423, `docs/EMBED.md`); construction rules as tests (U7, #427). This replaced units U6-U8 of the UI overhaul plan.
2. **UI overhaul, settings window (`docs/plans/2026-10-31-1754-feat-wisp-ui-overhaul-plan.md`):** controls and a scroll page (U3, #410), the settings window and wispd settings (U4, #411), settings pages, search and safe writes (U5, #420). U1-U2 merged earlier (#288). U9-U10 (TUI and CLI output) are open.
3. **One-surface follow-ups:** Health and Spend say "out of date" (#432); replayed turns no longer read the host keyboard and mouse (#433); Audit, Spend and run-card counts size from the text scale (#443); the one-surface guards catch bracket reads and ring-less text fields (#444, `docs/plans/2026-11-29-1508-fix-one-surface-guard-hardening-plan.md`).
4. **Close the gap (`docs/plans/2026-11-27-0317-feat-wisp-v1-gate-close-the-gap-plan.md`, all units merged):** U1 (#442) attempts safe and reversible work instead of refusing, retries a blocked step another way, falls back to general tools when a skill or app is missing, and keeps a small hard-stop set that still asks and fails closed. U2 (#445) reads the blank check's luma from the normalize pass, about 2.5 s less per turn on a 3440x1440 screen (`docs/research/2026-11-29-screenshot-time.md`). U3 (#448) adds `wispd label walk` and `docs/runbooks/label-gate.md`. The owner gates (live turns for U1's behaviours and the gauntlet rerun) are still open.
5. **macOS arm64 DMG (`docs/plans/2026-11-23-0014-feat-wisp-macos-arm64-dmg-plan.md`):** a `mac-dmg` release job on `macos-15` that builds, signs, notarizes and verifies an arm64 `.dmg` (#426). The release now waits for it and ships the `.dmg` as an asset (#447), and the job checks the macOS surface instead of the Linux suite (#449). No release has published a `.dmg` yet; signing and notarization credentials and a live Mac check are owner gates.
6. **Act and tools:** live questions (weather, news, scores, prices) are looked up on the web instead of refused (#392); move the focused window to another monitor (#396); focus goes to the most recently used matching window and checks it (#405); renaming selects the whole name first (#406); per-run job memory (#397).
7. **Speed and robustness:** screenshots encode once (#402); STT trailing hallucinations and route latency fixed (#421, `docs/plans/2026-11-23-0200-fix-stt-hallucination-and-route-latency-plan.md`); no crash without an accessibility bus (#394); `wispd doctor` does not fail a clean install for a missing `dayflow` (#391).
8. **Gauntlet and isolated session:** sandbox `mkdir`/`touch` and `jev` out of the default grounding chain (#390, the owner decisions under Open decisions); sandbox grep (#395); modifier chords through Hyprland (#398); an accessibility bus for the test session only (#404); `move_window` allowed in dev runs (#403); a missing gauntlet checkout is cloned (#393).
9. **Look and hygiene:** brand ink and paper surfaces with the Omarchy accent (#407); dead code and stale Jev references removed (#401, #409); three flaky tests made deterministic (#399, #400); the self-hosted Argus reviewer dropped (#408); `lint:lessons` guards (#446); docs fixes (#441).

## Next, in order

New work follows "Areas and order" above, starting with areas 1 and 2. The release steps below still decide the stable v1 tag. A release candidate is not a waiver or a pass of the stable-v1 gate.

1. **Rerun the gauntlet.** #307 (F1-F12 and Delete keys), #308 (act prompt: Enter after single-line typing, verify once) and #310 (`[eval] since` gate window; act results say "Dry run" when nothing ran) are merged. Rerun the gauntlet on the isolated session and record the result next to `docs/research/2026-11-02-gauntlet-reruns.md`.
   - **Click finder: decided 2026-11-15 (owner).** Every model default stays on OpenRouter; local models are optional and need testing before any default change. The measurements that informed it (TLY-450/TLY-451): Click probe, 9 known targets per monitor, isolated session, 2026-11-01 to 2026-11-03: local `qwen2.5vl:3b` 7/9 and 6/9 (median miss 31-35 px, but about 30 s per click on CPU); hosted `llama-4-maverick` 4/9 and 6/9 (49-58 px); hosted `gemini-2.5-flash` 2/9 and 3/9 (102-140 px); base `lfm3-vl:2b` 0/9 grounded, because wisp cannot yet read its `[x, y]` 0-1000 answers. On 2026-11-03 the owner set every model to hosted for now, which makes clicks fast but the least accurate; local is the accurate option once it is fast. Ollama's arm64 Linux build is CPU-only, so the Apple GPU (Vulkan, Honeykrisp) is unused (TLY-485).
2. **The "I can't" refusals (the main gap against HeyClicky): code merged, owner check open.** Close-the-gap U1 (#442) attempts safe and reversible work instead of refusing, retries a blocked step another way, falls back to general tools when a skill or app is missing, and keeps a small hard-stop set that still asks and fails closed; #392 already looks live questions up on the web. What is left is the owner gate: live turns on the owner's desktop for those behaviours, and the gauntlet rerun in item 1, before refusals count as closed.
3. **Latency:** screenshot capture (#402 encodes once; close-the-gap U2, #445, takes about 2.5 s off each turn on a 3440x1440 screen, `docs/research/2026-11-29-screenshot-time.md`), onboarding timing, voice latency.
4. **Owner reinstall from `master`,** and the real compositor and voice checks that tests cannot do: drawing, pointing, rings, arrows, highlights, guided steps, the interactive voice test, and the update/rollback smoke test in `docs/INSTALL.md`'s release checklist.
5. **Owner-labelled real turns, to 50 or more at 60%.** Run a varied set of real tasks across apps and label them with the rating controls, `wispd label walk` (#448; steps: `docs/runbooks/label-gate.md`), `wispd dev review` and `wispd eval`. Judge output is not an owner label. The owner chose to count only turns from the shipped build: `[eval] since = "2026-11-03"` (#310). The 35 older labels (26%) stay on disk as history.
6. **Clean-box `wispd onboard` and `wispd doctor`** on an Omarchy box with hosted keys only. The gauntlet host was reinstalled fresh from `master` on 2026-11-15 and serves as the first clean box.
7. **Tag `v1.0.0`.** Prereleases (rc.4 published; rc.5 tagged) do not count toward it. The tag only follows the gates below.

After v1:

- Dictation uplift + voice (`docs/plans/2026-11-14-0100-feat-dictation-voice-uplift-plan.md`): 450 ms plain-dictation parity, 20 s correction window, screen-aware compose from window text, new hosted talk-back voice.
- Agents + memory + home (`docs/plans/2026-11-14-0100-feat-agents-memory-home-plan.md`): named persistent agents with Stop/Retry cards, run-record index, suggestions feed (Do it / Adjust / No), one home surface. No faces v1; no ambient routing; no notch.
- Connectors + proxy decision (`docs/plans/2026-11-14-0100-feat-connectors-proxy-bundle-plan.md`): Gmail/Calendar/Drive/Notion/Linear v1 slice with multi-account, custom MCP registry, proxy spec only (BYOK stays default).
- Consolidated sequencing: `docs/plans/2026-11-14-0200-feat-wisp-full-roadmap-plan.md` (one ordered phase list; child plans own unit detail).
- Debug suite (TLY-484): one opt-in switch that keeps a local, per-user record of every model call (brain, answers, grounding, speech, judge: model, prompt, reply, tokens, cost, latency) and every tool call, including OpenCode helpers. OpenCode needs no fork: its 2.x plugin hooks (`session` context and model-request hooks, `tool` execute before/after, the event stream) cover it, installed in Wisp's private OpenCode home. Brainstorm, then plan.
- Local models on the Apple GPU (TLY-485), then teach wisp LFM-VL as the local click finder (grounding post-training below, TLY-451).
- Grounding post-training (`docs/plans/2026-11-01-1139-feat-wisp-grounding-posttrain-plan.md`): U1-U3 are done in #295, U4-U12 are open. It ends in a measurement; switching the default grounding model is a separate decision.
- UI overhaul (`docs/plans/2026-10-31-1754-feat-wisp-ui-overhaul-plan.md`): U1-U5 are merged (#288, #410, #411, #420); U6-U8 were superseded by the one-surface plan, which is complete (#422-#431); U9 (TUI) and U10 (CLI output) are open. Terminal output and TUI PRs 6-9 belong here too.
- Multi-OS and the Rust core: parked until the Omarchy v1 gate passes (`docs/research/2026-10-31-multi-os-prep.md`, #282).
- Model learning, only after clean outcome labels, safety review and a held-out evaluation exist. The removed training stack is not coming back for this.
- Interactive scratchpad mini-explainers, richer on-screen 3D, and lightweight macOS/Windows menu-bar companions. Experimental adapters are not supported ports.

`wisp.observer` remains the intended primary domain, not a verified deployment. Stable `v1.0.0` is not yet shipped: `v1.0.0-rc.4` is the latest published prerelease, and the gates below decide the final tag.
Publish the homepage and bootstrap only after authenticated DNS access, HTTPS,
artifact checks and an actual install-command receipt. Release checksums are
not a signature or an independent signing trust root; no signed-bootstrap
claim is made without one. The trial proxy remains off.

Companion follow-up: the pill continuity change is implemented, but
`buddy.js` still uses its 0.30-second entry delay. R6's proposed reduction
needs a real capture/overlay check before changing screenshot-clearance
timing. No native GUI smoothness or latency improvement is inferred from
the browser illustration.

## v1.0 gate

- [ ] `wispd eval` passes `[eval] gate_rate` (`60%`, decided by the owner 2026-10-27) over at least 50 labelled turns.
- [ ] `wispd onboard` and `wispd doctor` pass on a clean Omarchy box with hosted keys only.
- [ ] Tag `v1.0.0`.

Current tally (`wispd eval`, 2026-11-03): 35 labelled turns, 9 right first time (26%): act 5/22, answer 1/4, launch 1/2, other 2/7. FAIL: the gate needs 60% over at least 50 turns, so at least 15 more labels. Most labels predate the recent fixes, so this understates the current rate.

## Open decisions

- **Gauntlet sandbox shell. Decided 2026-11-15 (owner):** `scripts/gauntlet/rsh` allows `mkdir` and `touch` inside the sandbox root, so terminal-make-dir can pass; everything else stays read-only.

- **Q3, the grounding `jev` fallback. Decided 2026-11-15 (owner):** `jev` is out of the default `[ground] providers` chain (now `control,a11y,vlm,uitars`; a saved config may still name it). `jev` is quick, but reading its output adds latency; it may return after v1 as a turn classifier, not as a click finder. Background, before the decision: The default `[ground] providers` in `wisp/config.py` is still `control,a11y,vlm,uitars,jev`, so `jev` is in the default chain. `JEV_ENDPOINT`, `_jev_locate` and the health `jev` endpoint still exist in `wisp/grounding.py`, `wisp/health.py` and `wisp/config.py`; `wisp/verify.py` only mentions `ask_jev` in comments. The options are to replace the fallback with an OpenRouter vision point call, or to drop it. The frozen Rust daemon (`rs/wispd`) still defaults `router` to `jev` and carries `brain::ask_jev`; that needs a separate parity follow-up.
- **Clacky extras.** Streaming speech-to-text and barge-in shipped (#161, #162). Recommended: drop journaled organize and deferred auth for v1.

## Not doing

- Local-first defaults or automatic local model promotion; explicit opt-in local model servers remain available.
- Model training or distillation in the installable candidate; future learning requires real data and an explicit separate decision.
- Supported full Windows desktop ports for v1. macOS is the first planned
  cross-OS release artifact: an arm64 `.dmg` from the `mac-dmg` release job
  (`docs/plans/2026-11-23-0014-feat-wisp-macos-arm64-dmg-plan.md`; #426, #447,
  #449). It is a release target, not a promised macOS feature parity port, and
  no release has published a `.dmg` yet.
- A decision model (Jev or pplx) in front of routing.

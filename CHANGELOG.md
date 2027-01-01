# Changelog

What changed for you, newest first. One line per change, written for the
person using Wisp, not for the person who wrote it.

How this file is kept:

- The first three lines under a version are its headline: `wispd whatsnew`
  and the Panel's one-time card show exactly those.
- A reporter is credited with `(thanks @handle)` at the end of a line, only
  when they said they want it.
- A number about users, downloads, installs or stars is written only with
  its source, as `(source: https://...)`. `tests/test_whatsnew.py` fails on
  one without.
- `Unreleased` is what the code on `master` does that the last release did
  not. A version heading is `## v1.2.3 - YYYY-MM-DD`.

## Unreleased

- While Wisp works on a task, it no longer takes another screenshot when the screen, focus and title are unchanged. The model is told the previous screen still applies.
- The Wisp desktop app now has a bottom control bar with the current state, Talk / Send & run / Stop Wisp, Cancel, today's spend and Close. Close closes the app window while Wisp keeps running.
- A Keys tab shows every shortcut, what it does, how to use it, and whether Hyprland has that exact chord registered now.
- Settings now has a budget card with today and this month against their caps, daily and monthly cap fields, and a Stop at cap switch. The bottom-bar spend figure opens it.

### Fixes

- Cancel and Stop now stop an active capture, a working turn or a spoken follow-up so Wisp no longer stays stuck listening or appears stuck closing.
- Starting listening twice no longer queues a duplicate turn, and pressing the stop or cancel hotkey never starts a recording when the daemon is offline.
- `wispd install` updates changed Wisp hotkeys instead of leaving stale binds behind, keeps unrelated binds, and does nothing on a second identical install. Cancel avoids the rating chord and composer fallback; conflicts with another app's bind are reported without overwriting them.
- The desktop app, its launcher and its release archive contents are installed and verified together, so an update no longer leaves the menu opening the old settings window.

### Docs

- Clarify README, roadmap, and release records for `v1.0.0-rc.7` and the Linux-only support scope.

## v1.0.0-rc.7 - 2026-12-29

- Wisp now includes a Quickshell command, run, and settings GUI.
- The v3 action engine now runs in the Rust core; the old v2 engine is removed.
- Receipts and a trace view show the steps behind a run.

### Docs

- Rewrite public documentation: crisp [`README.md`](README.md), CE-style [`ROADMAP.md`](ROADMAP.md), [`docs/README.md`](docs/README.md) index, research/solutions indexes; remove stale handoffs and duplicate roadmap; consolidate design spec pointers ([`DESIGN-v2.md`](DESIGN-v2.md) canonical).
- Add [`docs/research/2026-12-18-skydive-and-opensky.md`](docs/research/2026-12-18-skydive-and-opensky.md) (Skydive + OSS wave); README positioning vs Skydive/OpenSky; roadmap Phase 1b units for steering, capture, double-Esc, and trust docs.

- fix: the default brain works again. OpenRouter retired `google/gemini-2.5-flash`, so every request failed with a 404; the default is now `google/gemini-3.5-flash-lite`, at the same price. A config that still names the old model uses the new one without being edited.
- fix: with `[act] engine = "v3"` and a Gemini, Gemma or Qwen3-VL brain, clicks land where the model aimed. Those models answer on a 0 to 1000 scale, and Wisp read the numbers as pixels.
- fix: the default `v2` loop now does the same: with a Gemini, Gemma or Qwen3-VL brain, clicks land where the model aimed.
- With `[act] engine = "v3"`, Wisp says a task is done only when it can check it: something on screen holds now that did not when the task began. Otherwise it says it could not confirm the result, and says so too when nothing needed doing.
- With `[act] engine = "v3"`, a command in a terminal is confirmed only by the shell's own report: turn it on with `wispd proof on shell` (bash 5.1 or later), which adds one line to `~/.bashrc`; `wispd proof off shell` removes it. Output on screen no longer counts after a command is submitted.
- With `[act] engine = "v3"`, you can let Wisp read web pages in Chromium: `wispd proof on browser` adds one start flag, and `wispd proof off browser` takes it out again. Chromium then does extra work for every page, and other programs of yours that use accessibility can read page text.
- fix: with `[act] engine = "v3"`, Wisp can read the text in a window through the accessibility tree. Every read failed before, so Wisp said it could not confirm work it had done. Password and secret fields are not read, and a read that missed anything on screen never proves that something is gone. Other parts of Wisp read a window as before.
- With `[act] engine = "v3"`, Wisp stops after three actions in a row that change nothing on screen, even when the actions differ, and says it got stuck.
- Wisp starts acting on a spoken request sooner: the check for a black or blocked screenshot no longer reads the whole picture a second time (about 2.5 s less per turn on a 3440x1440 screen, about 1 s less on a laptop screen).
- A black or screenshot-blocking window is caught again before Wisp answers about it: Wisp retries with a window capture, then reads the window's text or says it can't see that window. The coordinate grid had been hiding such frames.
- `wispd label walk` steps through the turns you have not labelled since `[eval] since`, showing what you asked, what Wisp did and its steps; one key labels each turn and the gate line updates as you go. `wispd eval --unlabelled` now lists the same turns. docs/runbooks/label-gate.md says how to reach the v1 gate.

## v1.0.0-rc.5 - 2026-11-30

- Blank-screen checks read brightness during image normalization, removing an extra pass over the capture.
- Release packaging split checks by platform and fixed publication of the platform-specific archive.

## v1.0.0-rc.4 - 2026-11-30

- Text on the bar, the on-screen overlay, the Panel and the settings window is one type scale, a step larger, and follows your desktop text size (WISP_TEXT_SCALE, up to 2x). The bar pill never grows past the bar, and buttons never get smaller to click; they grow only when a large text size needs the room.
- The separate console app is gone: its views (Home, Activity, Memory, Tasks, Health, Spend, Audit and Binds) now live in the settings window. The launcher's main entry opens `wispd settings`, the Panel action is removed from the launcher menu (Listen, Stop and Settings stay), and `wispd install` rewrites the launcher entry for you.
- The Panel now scrolls when it is taller than your screen, and its Settings tab is a short Quick tab: a health line, your quick settings, and "open settings" (on every tab) for the full settings window. Quick settings still save while Wisp is not running.
- The Health and Spend pages of the settings window say "out of date" when Wisp stops updating, instead of showing the internal text state.stale.
- At a large desktop text size (WISP_TEXT_SCALE up to 2x) the settings window's Audit and Spend tables and the run card no longer cut off times, decisions, calls, steps, durations or change counts with "...": columns widen to fit, and a row moves its name or app to a second line when the window is narrow.
- The website shows the orange flame, the same mark as the app icon; the old blue 3D flame is retired, and the README pictures are the current Panel and settings window.
- Another bar or panel can now show Wisp with the same words Wisp uses: `wispd status --json` includes the word and tone, `wispd status --table` lists every word without Wisp running, and `wispd watch` adds them to each state line. docs/EMBED.md explains how.
- Screen readers now name the Panel tabs, the settings sidebar, the Quick tab's health line and the answer box for a question, and the settings window shows where focus is when you move to a new page.
- The bar now uses the same words as the Panel and overlay: working, hearing, your call and that failed, instead of acting, thinking, needs you and error.
- The settings window now has every setting on its page, with search across names, help and keys. Values are saved one at a time with saving, saved and error shown on the row, and the window says when Wisp is not running or a page cannot be read.
- `wispd settings` opens a separate settings window, or brings it forward if it is already open; the launcher has a Settings action too.
- Wisp's own windows and bar use its ink and paper surfaces in your Omarchy theme's light or dark mode, with the accent and the ember still taken from your theme.
- Renaming a file to a name with an extension no longer doubles it (final.txt.txt): Wisp selects the whole old name before typing the new one.
- "Focus the browser" with several browser windows open goes to the one you used last, and Wisp only says it worked once that window is in front.
- Screenshots are about a quarter faster (about 720 ms down to 520 ms on a laptop screen), with the same image.
- Ask Wisp to move a window to your other monitor (or left, right, up or down) and it does it, and only says so once the window is there.
- Wisp no longer quits on a desktop where the accessibility service isn't running; it reads window text another way (OCR, then the screenshot) instead.
- Wisp now looks up weather, news, scores, prices and similar live questions on the web instead of saying it can't; this sends the question to OpenRouter's web search, and `[web] search = "false"` turns it off.
- `wispd doctor` no longer fails a fresh install for a missing `dayflow`; it is needed only when the opt-in activity sense uses it.
- Wisp checks the screen before it says a task is done. If its last key press, typing or click did not land, it says so or tries again, instead of reporting success it never saw. When the model gives no answer at all, Wisp says it couldn't do it.
- A new install does not copy personal skills or a private constitution into memory. `wispd sync` writes a memory block only when `[memory] constitution` names a file, and it imports skills only from `[skills] import_dir`. The default speech prompt is a short product list.
- Double-tap Control to type a question instead of speaking it: a small box opens, Enter asks through the same conversation as voice, and Esc closes it. If your desktop cannot bind a lone Control key, `[composer] fallback_chord` (default `SUPER + SHIFT + SPACE`) opens it.
- Answers use the text of the window you are in: Wisp reads it from the accessibility tree, then the cua tree, then OCR when `tesseract` is installed, and quotes it to the model as untrusted reference. Sensitive windows give nothing, and that text stays out of logs.
- On more than one monitor, points, the cursor buddy and your ink follow the monitor of the window you are in. Walkthrough steps finish when you click the target or when its label text changes, so they notice what you actually did.
- The cursor buddy is smaller and calmer (no ripple or glow, one short label per state, still in reduced motion), and your ink is drawn from a fixed hand-drawn wobble, so a replay traces the same path.
- Wisp knows 89 apps, up from 17: Linux desktop apps first, then common web apps, each with its own shortcuts and walkthrough lessons.
- wisp.observer has a new minimal hero: a comet mark on a three-color palette of ink, paper and ember (#353).
- WordInk speech to text fails over to the hosted Groq path in 2.5 seconds instead of waiting up to 30: a hung or slow local transcript no longer stalls the turn.

## v1.0.0-rc.3 - 2026-11-09

- Walkthrough steps look like what they ask: a ring to click, a dashed ring to hover, a soft area, a small handle to grab, a curve for a drag, and a "say continue" chip with a step counter when Wisp cannot see you do it. Marks hold still when your desktop has reduced motion on.
- Wisp tells you when OpenRouter's US region refuses a turn (`region_denied`) instead of failing silently. `region_denied` appears only when every request Wisp sent was refused by the US host; a fallback that fails another way, such as a timeout, gives `brain_down` (#340, #347).
- `[brain.openrouter] region = "us"` routes brain calls that use the `openrouter.ai` host through the US endpoint; Jev grounding still sends target text to the global endpoint. `wispd doctor --live` shows the region check and OpenRouter's own reason (#340, #347).
- A rule-based router decides the turn type first and uses a model only for the ambiguous leftover when `[router] ambiguity_model` is set; with `[grader] enabled = "true"` one model grades each finished task in the background and logs a lesson (#341).
- Optional WordInk speech to text: `[stt] provider = "wordink"` transcribes through a running WordInk desktop app on your machine and falls back to the hosted speech to text if it is not available (#342).
- The Chrome extension connects through native messaging, with a side panel showing each step and a Stop button, and asks for no site access at install (#350).
- Moving the mouse or pressing a key stops a background run, not only a real-pointer one (#335). Typed text is read back to confirm it landed (#345). Clicks on windows whose accessibility tree is blind trust a confident vision target (#334). Capture steps wait while the screen is locked instead of retrying (#337).
- A bare "how do I..." can be answered with one spoken, pointed step (#329).
- `wispd install --agents` works with the pinned ori build, the agent runtimes stay executable after the daemon hardens your data folder, and `wispd doctor` can read the US model list (#346).
- "Show me how to rebase", "teach me vim macros" and "I want to learn layers" now start a walkthrough, and every step says why it matters, not only what to click. `[teach] auto = "false"` turns the new routing off.
- The browser lane has a proper extension: connect it from a side panel with a Stop button and a step log, allow Wisp one site at a time, and it stays connected across browser restarts (`wispd browser install-host --dev`, then press Connect). It is built from source for now: see `docs/BROWSER_LANE.md`.
- `wispd config keys` now groups every setting by page (voice, pointer, agents, models, budget, connectors, advanced) and lists the push-to-talk key and the answer model keys; `wispd config set` checks them for a valid form before writing.

Merged since `v1.0.0-rc.2` (#261-#305), grouped by kind:

- feat: the gauntlet, a battery of live cases for `wispd dev` (#291), and an isolated Hyprland session so test runs leave your desktop alone (#295).
- feat: the default brain is `google/gemini-2.5-flash` (#299). Hosted models stay the default and local servers stay off.
- feat: the first step of the settings window, a type scale and settings metadata (#288).
- feat: terminal output is shared and width-aware: `wispd doctor` leads with the verdict (#276, #277), onboarding is a checklist (#278), and the installer shows its steps (#279).
- feat: the site gets a playable desktop with drawings (#273) and a `/light/` preview with a real-time orb (#274, #285). The Wisp flame 3D asset is added (#293).
- fix: clicks land where aimed on mixed-scale layouts, and fractional or loosely labelled point replies are accepted (#292, #298).
- fix: a non-English turn on the default router gets a reply in that language (#286).
- fix: the Jev router is fully removed (#284), after replay fixtures moved to the act router (#261).
- fix: release and install checks: attestation sidecars in checksums (#262), first-run readiness (#264), and review findings on the safety gate, RC updates and CI (#281).
- fix: the agent asks before running tests after it wrote executable files (#265). Gauntlet runs no longer trip wisp's own policy blocks or overlay (#302, #303).
- test: the suite is hermetic and no longer reads your desktop or environment (#296, #304), and gauntlet results and driver fixes are recorded (#297, #300, #301).
- docs: the roadmap and plans are synced with what merged (#275, #289), plus the gauntlet, UI overhaul, grounding post-training and light orb plans (#283, #287, #290, #294), multi-OS prep notes (#282), a next-tasks handoff (#280) and the gauntlet reruns (#305).

## v1.0.0-rc.2 - 2026-10-30

- `wispd update` saves a backup of the Wisp files it replaces and checks them against the release afterwards; `wispd update --rollback` restores them, and `--restart` checks the daemon answers. Install, update and `wispd doctor` show a preflight and stop before writing when something blocks.
- Background agents are live: "agent, fix the tests" starts an OpenCode session that reports progress, asks you out loud for answers and for permission on risky steps, takes follow-ups and can be cancelled. Onboarding (or `wispd install --agents`) downloads the pinned ori and OpenCode for you, and the agent can read your memory unless you set `[agents] mcp_memory = false`.
- Draw on your screen and ask about it: Wisp draws rings, arrows and highlights, and you can scribble on the screen to point at what you mean.
- Your agent tasks and short dictations no longer appear in a command line another account on the machine could read: Wisp hands them to the agent runtime and to the typer on stdin.
- Walkthroughs: Wisp can teach you a task step by step, spoken and pointed, and you can save a lesson, replay it and resume one you paused.
- Answers start sooner: the first clause is spoken as soon as it is ready, speech is transcribed while you still hold the key, and pressing the key while Wisp thinks cancels that turn and starts a new one.
- Ask chips: a quick tap of the talk key shows up to three things you can ask in the app you are in, for your first seven days.
- Selected text, a copied image or a file you pointed at can ride along with a question that says "this" or "that". Nothing is read between key presses.
- What you type into an answer card, a rating note or a 3D-part question no longer appears in a command line another account on the machine could read; the panel hands it to `wispd` on stdin (`wispd choice --stdin`, `wispd ask --stdin`, `wispd label set --stdin`).
- Wisp speaks and understands other languages: it answers in the language you spoke, picks a matching voice when one is installed, and says so once when it has none.
- Dictation keeps what you said: a failed insert loses nothing (`wispd dictate history`, `retry`, `copy`), a killed session is recovered on the next start, and the cleanup pass cannot change your words.
- Your transcripts, replies and traces are private to your account: files are readable only by you, and older ones are tightened when the daemon starts.
- Pressing the talk key before the daemon is running now records privately too: the recording is readable only by you, same as when the daemon runs.
- Spoken replies no longer appear in the speech program's command line: the text is passed on stdin, so another account on the machine cannot read it while it is spoken. A custom `[voice] cmd` now reads the text from stdin, and `{text}` is ignored.
- `wispd update` checks a release against its published SHA-256, installs only when you say yes, and refuses a release that is not newer than what you have.
- Blank windows: Wisp paints over password managers and other sensitive windows in every screenshot, and takes none while one has focus.
- Helpers: name a background helper, give it a folder and notes, and ask for it by name. Routines wait for the network instead of counting an offline miss as a failure.
- The Omarchy tutor answers "how do I do this in Omarchy" from your own machine's bindings and config.
- Answer cards can show one picture from an allow-listed host.
- Answers and other text in the panel are shown as plain text, so an answer that contains an HTML image tag no longer makes your machine request that address.
- `docs/TRUST.md` lists every outside host Wisp can contact, what it gets, who holds the key and what you control, and a test keeps it true.
- Voice speed goes from 0.5 to 1.5 times, and you can say "talk slower" or "talk faster".
- Linux only: the macOS and Windows code paths are removed.
- Voice polish: a captions toggle (say "turn off captions"), a fallback to your default mic when the one you picked is gone, the answer on your clipboard when the speaker is muted, and no announcements while you are on a call or sharing your screen.
- Browser lane (off by default): a small extension lets Wisp work in a tab group in your own browser. You pair it with a code, watch it work and press Stop to end it; it never fills password, one-time-code or card fields.
- 3D parts (off unless a model host is allowed): an answer can show one small glTF model from an allow-listed host that you can turn; click a part and Wisp asks one question naming it. It needs no GPU and gives the pointer back when the answer goes.

## v0.9.0 - 2026-09-30

- Hold the talk key and speak, or tap it once to start open capture and again to stop; the `[audio] seconds` limit is the safety ceiling.
- Wisp shows an orb with working states and a popup panel from the Omarchy bar, and answers, choices and errors surface on their own.
- Computer use goes through the same act loop as everything else, so "open the terminal and..." is one turn.
- You can mark a turn good or wrong from the orb, and a soak report shows how routing did.
- Opening an app by name falls back to your default terminal launcher when your configured terminal is missing.

## v0.1.0-rc1 - 2026-09-29

- First release candidate: Super+D push-to-talk, routing each request to launch, tool, agent or answer, a risk-tiered toolbelt, answers with a screenshot when you ask about the screen, and memory of your recent turns.

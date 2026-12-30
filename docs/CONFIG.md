# Wisp config reference — `~/.config/wisp/config.toml`

Flat TOML, edited live via `wispd config set <key> <value>` (no
restart) or the Settings tab in the GUI. Every key has a default.

## [hotkey]

| key | default | meaning |
|-----|---------|---------|
| `mod` | `"SUPER"` | modifier for push-to-talk |
| `key` | `"D"` | key for push-to-talk (SUPER+D) |
| `cancel_key` | `"C"` | key for cancel/stop beside the talk key under ALT (SUPER+ALT+C by default, or CTRL if the talk modifier already includes ALT) |

`wispd install` registers these binds and the rating bind
`mod + ALT + key` (Super+Alt+D by default; `mod + CTRL + key` when `mod`
already holds ALT, since Omarchy owns Super+Shift+D). Install writes the
binds to `~/.config/hypr/bindings.lua` and preserves unrelated lines. A second
install with the same config changes nothing. Changing a hotkey setting does
not move the live bind until you run `wispd install` and restart `wispd`.

### What each shortcut does

| Shortcut | Action |
|----------|--------|
| Talk chord (default `SUPER + D`) | Hold to record; release to submit. A refresh of the binds registers both hold and release. Starting again while listening does not send a duplicate turn. |
| Talk chord while a choice waits or a turn runs | Speaks an answer into the pending prompt, or says stop / wait / never mind to interrupt the current turn. |
| Cancel chord (default `SUPER + ALT + C`) | Tap to cancel an active recording without sending it, or to stop the current turn while Wisp is working. Releasing the talk key after a cancel does nothing. |
| Rating chord (default `SUPER + ALT + D`) | Tap after a finished answer to mark it wrong and open the one-line note. |
| Double-tap Control | Opens the text composer. Enter sends; Esc closes. If the Control binds cannot be installed, use `[composer] fallback_chord` (default `SUPER + ALT + X`). |
| `Esc`, `Enter`, `1` to `9` | In-turn keys, active only inside the `wisp` Hyprland submap while Wisp acts or waits. `Esc` stops or closes a choice; `Enter` picks the yes option; a number picks that option. `[keys] submap = "false"` turns these off. |

Cancel and rating use ALT beside the talk modifier, except that ALT is replaced
by CTRL when the talk modifier already contains ALT. The cancel chord avoids
the rating chord and the composer fallback chord; if the configured
`cancel_key` would collide, Wisp chooses the first free key from `C`, `X`, `V`,
`B`, `N`. If an unrelated Hyprland bind owns the resulting chord, install
warns, leaves that bind untouched and does not add the cancel or rating bind.
Pick another `cancel_key` (cancel) or another talk key (rating) and rerun
`wispd install`, then restart `wispd`. Changing the rating chord requires
changing the talk key because they share a modifier and key.

The talk, cancel and rating actions need `wispd` running. Explicit
`wispd trigger start`, `stop` and `cancel` fail with a message when the daemon
is offline; they never start a standalone recording. The cancel action stops
both capture and a turn already in progress, including a spoken follow-up.

`wispd binds --json` returns `hotkey` with the configured modifier, key and
talk chord; `hyprland` (reachable); `binds` (live Wisp binds reported by
Hyprland); and `actions` (one entry per shortcut with `id`, `title`, `keys`,
`description`, `state`, `detail`, and the composer's `fallback`). States are
`ready` (registered with the current chord), `partial` (for example hold
registered but release missing), `not_installed` (configured chord absent),
`unavailable` (Hyprland unreachable), `disabled` (composer turned off), and
`in_turn` (Esc / choices, active only during a turn). The desktop app Keys tab
shows the same actions and their live state.

## [keys] — keyboard submap (Linux/Hyprland)

| key | default | meaning |
|-----|---------|---------|
| `submap` | `"true"` | register the Wisp keyboard submap while a turn acts or waits |

### Voice answers during a parked or running turn (#110)

While `ctl["busy"]` is set (a turn is deciding, acting, or parked on
`awaiting_choice`), a normal `listen` does **not** start a new turn. Hold
`Super+D` (or send `listen` with `phase: start`, then release with
`phase: stop` / a second toggle):

- With a pending prompt: the daemon records a **mini-capture** tagged
  `mini: choice`, transcribes it, and maps speech to an option via
  `wisp/voicepick.py` (yes/no, ordinals, label overlap). Mapped picks
  call the same `choice` broker as a chip click; unmapped speech leaves
  the card up and TTS says "didn't catch that".
- With no pending prompt but a turn in flight: `mini: stop` — spoken
  stop / wait / never mind / cancel sets `interrupt` like `wispd interrupt`.

The running turn keeps its status surface; mini-capture never calls
`begin_turn`. See `docs/IPC_CONTRACT.md` for reply shapes and trace events.

While a turn is `acting` or `awaiting_choice`, `wispd` registers and enters
a Hyprland submap named `wisp` and leaves it on every other status:

| state | keys |
|-------|------|
| `acting`, or waiting with no options | `Esc` stops the turn |
| `awaiting_choice`, n options | `Esc` stops, `Enter` picks option 1 (the "yes" of a confirm), `1`..`min(n,9)` pick that option |

The keys are modifier-free but exist only inside the submap, so they never
shadow a global bind or typing outside those states. Pointer backends do not
take focus, so `Esc` stays reachable while cua acts. Design notes:

- Registered at runtime through the bind registry in `wisp/hypr.py`
  (`hyprctl eval` / the request socket), never by editing `bindings.lua` or
  anything under `/usr/share/omarchy`. Nothing is written to `~/.config/hypr`.
- Every bind's description starts with `wisp:`. If a submap named `wisp`
  already holds binds without that prefix, Wisp reports the conflict in
  `wispd.log` and runs voice/mouse only; it never overwrites them.
- The daemon leaves the submap on idle, on shutdown, and at startup (clears
  what a crash left). The `Esc` bind itself also leaves the submap, so a dead
  daemon cannot strand the keyboard in it.
- `Esc` runs `wisp/fastkey.py --sock <wispd.sock> interrupt`: the same IPC
  `interrupt` command as `wispd interrupt`, without importing the daemon
  (cold `wispd interrupt` is about 120 ms; `fastkey.py` about 20 ms).
- The agent's own `key` tool steps run outside the submap so a scripted
  `Esc` cannot stop its own turn.

## [audio]

| key | default | meaning |
|-----|---------|---------|
| `seconds` | `60` | max capture per press — hold `Super+D` (release to send) or `wispd trigger start` then `stop`; bare `wispd trigger` toggles; this is only the safety ceiling |
| `whisper_model` | `"ggml-small.en.bin"` | ggml model file name |
| `device` | empty | the mic to record from, a `pw-record --target` name or an `arecord -D` device. Empty records from the system default. When the named mic is gone (the recorder exits inside about 0.35 s), the turn records from the default mic instead and one toast says so (a call does not hold that toast). Under PipeWire the named mic is recorded with `node.dont-fallback`, so a missing one fails instead of silently using the default. It tries once; if the default fails too, the turn ends with the usual "recording produced no audio" error, never a hang |

## [browser] — watchable browser lane

| key | default | meaning |
|-----|---------|---------|
| `lane` | `"off"` | `"extension"` lets the `browser` tool work in your own Chromium through the Wisp extension, in a tab group beside your tabs. Off, the tool is not offered to the model and a call does nothing |
| `port` | `47315` | loopback port an older unpacked extension polls (1024 to 65535); the current extension uses native messaging instead and needs `wispd browser install-host` |

Setup, the rules it keeps and Stop: `docs/BROWSER_LANE.md`.

## [stt] — speech-to-text

| key | default | meaning |
|-----|---------|---------|
| `provider` | `"openai"` | `openai` (compatible audio API, hosted Groq by default), `local` (whisper.cpp) or `wordink` (optional: a running [WordInk](https://github.com/duketopceo/WordInk) desktop app on this machine, through its loopback local API; Neural Engine or GPU, no audio leaves the computer). With `wordink`, any failure (app not running, no installed model, error) falls back to the hosted `openai` settings below, so it can never leave you without speech to text. Install and onboarding never need WordInk; onboarding only suggests it when it finds the app running with a model installed. Streaming is off with `wordink` |
| `wordink_model` | blank | with `provider = "wordink"`: the WordInk model id to use; blank picks an installed Parakeet, else the first installed model |
| `wordink_timeout_s` | `2.5` | with `provider = "wordink"`: seconds to wait for the first local transcript before failing over to the hosted `[stt]` openai/Groq path. A slow success at or past the deadline is refused the same way |
| `base_url` | groq URL | endpoint for `openai` provider |
| `model` | `whisper-large-v3-turbo` | STT model id |
| `key_env` | `GROQ_API_KEY` | env var / `.env` key name holding the key |
| `prompt` | `Wisp, wispd, Omarchy, Hyprland, OpenRouter` | vocab priming (names, jargon). A short product list; set your own comma-separated terms to extend it. The recognizer keeps at most 14 terms |
| `language` | `auto` | the language you speak. `auto`: the hosted model detects it and the answer and the spoken voice follow it. Or pin one (`es`, `de`, `fr`, `ja`, `pt-BR`, ...). English changes nothing. The local `small.en` model is English only: with `provider = "local"` and a `.en` model a non-English language is refused out loud, not guessed. Dictation is typed in the language you spoke and never translated |
| `streaming` | `true` | with the `openai` provider, send finished chunks of a long utterance while the key is held, so only the last part is left to transcribe on release; any failure falls back to one request for the whole recording |

## [web] — role web apps

| key | default | meaning |
|-----|---------|---------|
| `mail` | `"https://mail.google.com"` | URL `launch mail` opens when the default mail handler is a browser; a native client (Thunderbird, Geary) is launched as usual |
| `calendar` | `"https://calendar.google.com"` | same, for the `calendar` role |
| `search` | `"auto"` | live web lookups for the answer route. A question about weather, news, scores, prices, exchange rates or the time somewhere else is answered with OpenRouter's web search. `auto`: on when the answer model is on OpenRouter; `true`: always on for those questions; `false`: never. Screen questions never search. Citations (title and URL) go to the turn trace; Wisp never speaks a URL |
| `search_max_results` | `"3"` | most web results one lookup uses, 1 to 10. OpenRouter bills the search per result |

An absent or empty key uses the default, so a config file without a `[web]` section works unchanged. Values cannot contain `#`: the config parser treats it as a comment.

## [memory] — opt-in constitution

| key | default | meaning |
|-----|---------|---------|
| `constitution` | empty | File whose own lines become the managed block in `MEMORY.md`. Empty means `wispd sync` and daemon start do not read a checkout or write that block |

## [skills] — opt-in skill import

| key | default | meaning |
|-----|---------|---------|
| `import_dir` | empty | Directory of `*/SKILL.md` trees. Empty means `wispd sync` imports nothing. The positional `wispd sync` argument overrides `constitution`; it is not an import directory |

## [growth] — private weekly recap

| key | default | meaning |
|-----|---------|---------|
| `weekly_recap` | `"false"` | Opt in to a once-per-week local recap of days, turns and recorded spend; no network or remote reporting |

The recap is off by default. `wispd recap --json` previews local data,
`wispd recap --claim --json` reserves delivery, and `wispd recap --off --json`
disables it. Recorded spend is not necessarily measured spend; see
`docs/GROWTH.md` for provenance and missing-data limits.

## [router] — turn-type router

Wisp decides what kind of turn this is (act, teach, answer, or hand-off to the computer-use agent) with rules first. A model is asked only when the rules cannot tell.

| key | default | meaning |
|-----|---------|---------|
| `ambiguity_model` | blank | `name:model` of a small fast model asked ONCE, at the start of the turn, for the turns the rules leave open (a statement with no verb, an unknown app, a question that carries an action verb). Blank never asks a model and the turn goes to the act loop as before. Example: `openrouter:nvidia/nemotron-3.5-lightning`. A slow, failing or unparseable answer falls back to act |
| `ambiguity_timeout_s` | `1.5` | how long that one call may take (0.1 to 10) |

No model is ever called between the steps of a running job or walkthrough, and a turn that arrives while a walkthrough is paused is decided by rules alone. `python scripts/router_latency.py` measures decision latency over `tests/fixtures/router_turns.json` with a stub model (no network); the model round trip it adds is an assumption you set with `--model-ms`.

## [grader] — end-of-task grader

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `false` | after an act-loop task finishes, one model grades the run (ok, partial, fail) and a short lesson is appended to `grades.jsonl` in the data dir. It runs in the background writer, after the task, never on the turn's critical path, and changes no label or route |
| `model` | blank | `name:model` for the grader; blank uses `[agent] model` |

## [agent] — action policy and optional grounding

| key | default | meaning |
|-----|---------|---------|
| `model` | `typesafe/jev-1.13` | Optional structured grounding model; not a turn-router hop |
| `answer_model` | `google/gemini-3.5-flash-lite` | model that writes answers (used when `brain.default` unset) |
| `session_turns` | `8` | turns of chat history kept in context |
| `screenshots` | `true` | allow screen capture for context |
| `confirm_timeout` | `120` | seconds a confirm card waits before it resolves as deny (clamped 5 to 600) |
| `risk_threshold` | `9` | Compatibility score gate for explicit route payloads; the denylist, `allow_shell`, confirmation tier and live-surface policy remain separate protections |
| `confidence_instant` | `0.95` | auto-accept cutoff |
| `confidence_ambiguous` | `0.8` | ask-choice cutoff |
| `allow_shell` | `false` | allow free-form shell tool (commands also pass a built-in denylist that is not configurable) |
| `autonomy` | `"autonomous"` | act-loop confirm policy (wisp/policy.py): `autonomous` runs reversible (T1) steps free and batch-confirms irreversible (T2) ones; `guided` confirms T1 steps too; `always_ask` confirms every tool call. Human-only (T3) steps hand off under every mode |
| `max_concurrent` | `3` | most background agent tasks at once |
| `task_timeout_s` | `1800` | lifetime of one background task |
| `goal_ttl_s` | `600` | seconds an open goal accepts follow-up utterances |
| `browseros_first` | `true` | `launch("browser")` prefers BrowserOS when its MCP server (:9200) is live |
| `password_manager` | `""` | `1password` lets the agent click quick-unlock/passkey prompts (never types a master password); `off`/empty disables |

## [brain] — pluggable answer brains

| key | default | meaning |
|-----|---------|---------|
| `router` | `"act"` | `act` (local fast paths, then the conversational act loop) / `chat` (answer without execution) / `off` (clarify); saved legacy `jev` or unknown values fall back to act without a decision-service request |
| `fast_path` | `"true"` | Under `router = act`, a bare launch of a catalogued app ("open firefox") or a plain question ("what does this error mean") skips the act loop and goes straight to the launch or answer handler, with no model hop. Compound requests, unknown apps and questions that carry an action verb still go to act. Also covers the instant command grammar (`wisp/instant.py`): a request made only of "scroll up/down N", "page up/down", "next/previous tab", "zoom in/out", "back", "forward", "reload", "new tab" (the tab, back, forward, reload and new-tab commands only while a browser is focused), "open <url or catalogued app>", "press <chord>" (navigation chords only: arrows, page, home/end, tab, zoom, space, F11, and the browser tab/nav chords; any other chord goes to the model) or "again" (repeats only scroll, page, zoom and tab navigation, within 45 s and the same window class) runs with no model call, through the same policy gate and tools as a model-chosen action; any leftover word sends it to act. `"false"` sends every turn to act |
| `default` | `"openrouter:<answer_model>"` | `name:model` selecting a `[brain.<name>]` provider |
| `fallback` | `""` | comma-separated `name:model` chain tried after `default` (e.g. `"mlx:ornith, ollama:ornith"`) |
| `allow_paid` | `false` | allow paid fallback entries (OpenRouter, or `paid = "true"` on the section); the U10 cap hook (`brain.budget_ok`, see `[budget]`) also applies; at a cap fallbacks are skipped, the primary runs unless `[budget] gate_primary` |
| `fast_model` | `""` | OpenRouter model id used for quick asks (the answer lane) instead of the `default` model, e.g. a small open-weight model for speed. Empty keeps `default`. Applies only when the `default` entry is the `openrouter` provider; fallbacks are unchanged |
| `teach_model` | `""` | OpenRouter model id used to plan a walkthrough (teach turns) instead of the `default` model, e.g. a larger open-weight model. Empty keeps `default`. Same rule as `fast_model` |
| `first_token_s` | `3` | a streaming entry must emit a token within this many seconds or the chain moves on; all entries failing ends the turn `brain_down` |
| `agent_runtime` | `"auto"` | spawned-agent runtime: `auto`/`opencode`/`codex`/`claude`/`devin`. `auto` uses the pinned OpenCode (installed by `wispd install --agents`) when it is ready, else the first of `codex`, `claude`, `devin` found on `PATH`. Only `opencode` runs as a live ACP session (progress, questions, follow-ups, cancel); the others are one-shot CLI runs |

Retries: one fast retry on connection refused/reset only; timeouts are
never retried. Once answer text has streamed, a failure ends the turn
instead of falling back.

### [brain.<name>] provider tables

| key | meaning |
|-----|---------|
| `type` | `openrouter`, `openai_compat`, or `ollama` |
| `base_url` | endpoint |
| `key_env` | env var name; may be `omaseal://service/account` |
| `paid` | `true`/`false`; defaults to true for `openrouter.ai` URLs. Paid fallback entries need `[brain] allow_paid` |
| `vision` / `tools` | capability flags — gates screenshots and tool schemas |
| `region` | `[brain.openrouter]` only: `global` (default) or `us`. `us` moves every OpenRouter call (answers, fallback, sense, grounding, recall embeddings, the eval judge) to `https://us.openrouter.ai/api/v1`; only the exact `openrouter.ai` host is rewritten. The US endpoint serves a subset of models (roughly 131 today; for example qwen/qwen3-vl-235b-a22b-instruct and google/gemma-4-31b-it yes, google/gemini-* and openai/gpt-4.1-mini no). `wispd doctor` reads `GET <base>/models` in US mode and lists each configured model the region cannot serve. Agent runtimes get no OpenRouter URL from Wisp, so they are unaffected. If the US host answers a call with 401 or 403 (for example an account without access to the US endpoint), Wisp reads OpenRouter's error message, logs it with the key redacted, and speaks "the us openrouter region refused the request" with the fix: set `region = "global"`. It never falls back to the global host on its own, so in-region traffic stays in region. With `region = "us"`, `wispd doctor --live` sends one 1-token chat call per configured OpenRouter model (`[brain] default`, `fallback`, `[ground] vlm_brain`, `[router] ambiguity_model`) to the US endpoint to prove the region; each costs a fraction of a cent. In global mode it makes no model call, and plain `wispd doctor` never makes one. Onboarding mentions the setting at the keys step |

Built-ins: `openrouter`, `ollama`, `lmstudio`, `mlx`.

## [budget] — spend caps (W14, reconciled with 7ec4236)

| key | default | meaning |
|-----|---------|---------|
| `daily_usd` | unset = `8.00` | daily cap on paid spend; blank = no cap; `0` blocks all gated paid calls. If unset, the deprecated `[brain] daily_cap_usd` is honoured as an alias (a one-time deprecation hint is logged); `[budget] daily_usd` wins when both are set |
| `monthly_usd` | `"160.00"` | same, per calendar month (20 days x the daily default, so it is never stricter than the daily cap) |
| `gate_primary` | `"false"` | `false`: at/over a cap only paid FALLBACK entries are skipped and the primary still runs (so the agent lives). `true`: every paid entry, primary included, is refused at the cap |

Policy table:

| situation | paid fallback | paid primary |
|-----------|---------------|--------------|
| under every cap | runs | runs |
| at/over a cap | skipped | runs (`gate_primary = "true"`: skipped) |
| ledger unreadable | skipped | runs (`gate_primary = "true"`: skipped) |

Local models are recorded (tokens, cost 0) but never gated. Rows live in
`~/.local/share/wisp/usage.jsonl`, the single ledger (`brain` makes one
`ledger.note()` per call and requests OpenRouter `usage.include`). Cost is
the OpenRouter-reported `usage.cost` when present, else a built-in price
table; an unlisted paid model is priced high so it cannot look free.
Rows from the old `~/.local/share/wisp/spend.jsonl` writer
(`{ts, model, cost, prompt_tokens, completion_tokens}`) are still read
and counted as paid openrouter rows (source `spend.jsonl`); nothing
writes that file any more. Inspect
with `wispd spend`.

## [local] — local model servers (opt-in)

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `false` | allow local model servers (llama.cpp Ornith, UI-TARS, jev-shim, ollama). Off: `wispd onboard` skips the local ladder, `[ground] providers` drops `uitars`, and `wispd install --units` skips the llama/jev-shim units. OpenRouter stays the brain either way |

## [trial] — capped first-run brain (off, not live)

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `false` | allow `trial:<model>` as a brain. Needs `url` too; never on in a shipped build |
| `url` | `""` | the trial proxy's https address (a loopback address may use http). The install sends a random per-install token, text only, never a screenshot or a provider key. See [COSTS.md](COSTS.md) |

## [clibrain] — answer through your own coding-agent CLI (off)

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `false` | allow `cli:claude` or `cli:codex` as a brain. Wisp runs the CLI once per turn with the text of the turn on stdin and never reads its credentials. See [COSTS.md](COSTS.md) |
## [handsfree] — double-tap to keep listening (opt-in)

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `false` | tap the talk key twice and the second tap keeps listening after release; the next tap sends. Off: hold-to-talk is unchanged. See [PRIVACY.md](PRIVACY.md) |

## [wakeword] — local wake word (opt-in)

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `false` | listen for the phrase with the local whisper.cpp model; nothing is sent and no screenshot is taken until it is heard. Refused over open speakers (headphones or `wispd install --echo-cancel`). The bar shows an open-mic mark while it runs |
| `phrase` | `"hey wisp"` | what to listen for |

## [health] — endpoint probes (U7)

Local endpoints only (Jev, every brain-chain entry, optional extras, a
loopback `[stt]` server); remote ones are never probed. Any HTTP answer
counts as up. Results appear as `health` in state.json and a
`health_changed` event fires on each transition.

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `true` | run the daemon's probe loop |
| `interval_s` | `30` | idle probe period |
| `press_stale_s` | `10` | on hotkey press, re-probe anything older than this |
| `timeout_ms` | `500` | per-probe timeout |
| `ollama` / `uitars` | unset | extra endpoint base URLs to watch |

`[health.units]` maps an endpoint name (`jev`, `brain_<provider>`,
`uitars`, `ollama`, `stt`) to a comma list of user systemd units.
`wispd models start` prints the `systemctl --user start ...` command for
the units behind down endpoints; `--run` executes it. `wispd doctor`
and `wispd models` show current health.

## [act] - act loop engine

Wisp has one desktop act loop, v3: one command per line, waits for a changed
screen, and refuses `done` when nothing changed. The old engine selector and its
`v2` tool-call loop were removed. Any `engine` key left in an existing config is
ignored.

| Key | Meaning |
|---|---|
| `first_token_s` | v3: seconds to the model's first token (1 to 60, default 8) |
| `max_tokens` | v3: most tokens in one reply (50 to 4000, default 400) |
| `settle_s` | v3: seconds to wait for a changed screen after a click, element press, Enter or `open` (default 1.5). A screen that cannot be read counts as unknown, never as unchanged. Other actions (typing, keys, scrolling) wait at most 0.4 s, and return as soon as a change is seen |
| `early_done` | v3: `"false"` (default) or `"true"`. After a turn whose screen changed, the decider's `task_done` (does the screen show the whole task finished) runs beside the next model call. At 0.8 or more, that turn's unrun commands (only when nothing in the turn was refused, blocked or skipped) are dropped and the usual verify-before-done runs on a fresh frame; the task ends only if it passes (otherwise the loop continues and early-done stays off for the run). Costs one model call per such turn. Keep it off until the decider probe gate passes |
| `replan_watch` | v3: `"true"` (default) or `"false"`. Watches the screen while one reply's commands run (see below). It is armed only when the decider can reach a model: with no key or `[decider] enabled = "false"` it stays off, because the offline rules always answer "ask". At most 2 drops per run; after that it is off for the run. A marked agent peer cannot set it |

While one reply's commands run, v3 also watches the screen (`replan_watch`). A change that is not small, more than 1 s after the last action went out, asks the decider's `needs_replan` (off the main thread, so stop stays responsive); at 0.6 or more, or when the decider fails or times out, the rest of that reply is dropped and the model is told why. Changes inside the action's own settle window never count.

v3 also stops after 6 model turns per task, on top of the `[agents]` bounds.

### Proof before done (v3)

The model finishes with one to three checks, then a summary. The checks are `shows "text"`, `gone "text"`, `#N value "text"`, `#N selected`, `#N off`, `changed` and `ran "command"`. Code judges them; all must hold. After work ran, at least one must be newly true compared with the first reading of the window. A window opened during the task counts as new. A window that was open at the start but first read after an action counts as unknown.

The task then ends `ACTED`. A missing check is asked for once. A check that cannot be shown ends `UNPROVEN`: Wisp could not confirm the result. `UNPROVEN` is never counted as success, and it is not retried. The same applies when a turn, step, time or spend limit is reached after a refused `done` and after work ran, unless the last step was blocked or refused: then the limit result keeps that reason.

"Nothing was needed" is only said when no changing action was attempted, and only for two kinds of goal: open or switch-to, and turn on or off (enable or disable). It is never said when the goal has another action word, or joins two things with "and", "then" or a comma. A declined, skipped, blocked, dry-run or unsupported action counts as attempted. The check must name something in your request, and text that reads like a button ("Turn on dark mode", "Enable X") is never a state. A turn-on goal needs `selected` or text saying on; a turn-off goal needs `#N off` or text saying off. An open goal needs the active window's title or app to contain every word your request names, short ones too.

How each check is limited:

- `shows`: text you asked for. A goal that opens, shows, focuses or switches may also match the current window's title or app, compared with the window active at the start. The title or app must then contain every word your request names.
- `gone`: needs a full read, no scrolling, and the neighbouring text still there. For a close, quit or exit goal it may instead mean a named window no longer exists.
- `#N off`: the element is off now and was seen on before.
- `changed`: only for a single view instruction that starts with its verb (scroll, expand, collapse, zoom, show or hide a panel, menu, sidebar or toolbar, back, forward, next, previous). A second clause or any action word such as delete, send or unsubscribe rules it out. Typed text is ignored in the comparison.

Text Wisp typed counts only when it shows outside editable fields. It also needs a confirmed Enter or newline, or a confirmed press of a submit-like button (Add, Save, OK, Send and so on), or a press after which no field holds it. In a terminal, once a line is submitted only `ran` counts (below).

Page Up, Page Down and the scroll command always count as scrolling. Arrows, Home, End and space count unless the action before them typed into or focused a field. After a confirmed Enter or submit press, earlier scrolling no longer blocks `shows`; it still blocks `gone`.

Window text comes from the accessibility tree only (never OCR or the cua tree) and is compared on this machine. These never count as proof: a partial or unreadable read, Wisp's own window, an unknown element state, two elements that match, a private field, `selected` alone for a goal that opens or runs something, and a `done` right after an action that did not run.

Common tasks that still end `UNPROVEN`, even when they worked:

- Typing into a document, chat box or editor without submitting it.
- Filling in a field, when the only sign is the text in that field.
- Opening an app whose title uses other words than yours, such as a short name.
- Sending or saving where the only sign is a vanished button or a moved picture.
- Anything in an app that exposes no accessibility text, such as a game, canvas or image.
- Results that were already on screen at the start, or that need scrolling to see.
- Playing or pausing media, dragging, resizing and drawing.
- Very large pages that cannot be read in full, when the check is `gone` or `changed`.

### Proof in terminals (v3)

An error message can repeat the very words a check looks for, so after v3 submits a line in a terminal, only `ran "<command>"` can prove the task. The answer comes from the shell, which knows each command's exit status. It is off until you turn it on:

```
wispd proof on shell
wispd proof status shell
wispd proof off shell
```

`on` adds one marked line to `~/.bashrc` that loads `assets/shell/wisp-proof.bash`; `off` removes exactly that line. It needs bash 5.1 or later as your login shell. Keep the line after your prompt setup, and open a new terminal. Without it v3 works as before and says it could not confirm a command.

Just before v3 submits a line, it leaves a request with a random id under `$XDG_RUNTIME_DIR/wisp-proof`, which only you can read. The shell answers with that command's exit statuses and a hash of its text, never the command or its output. Without a request nothing is written per command.

`ran` holds only when all of these are true. Anything else is `UNPROVEN`:

- the window has one terminal, and its front program is a bash at its prompt with the hook (not another tab, an editor, `ssh`, `tmux` or another shell);
- the shell's hash equals the one line v3 typed, and every exit status is 0;
- no function, complex alias or missing program took part, and the line has no `;`, `&`, `||`, redirect, substitution, glob or line break;
- your whole request matches one of a fixed list of forms, and the command is the one that form asks for.

The forms are: delete a file or a folder, make a folder or an empty file, copy, move, rename, show a file, show its first or last lines, count its lines, words, characters or bytes, search it for a word, list files, where am I, the date or time, who am I. For any other program, say the command itself ("run git status"); it must match exactly. Every other word means unproven, except politeness and "in the terminal". So "delete a.txt and b.txt", "delete a.txt on the server" and "remove duplicates from names.txt" are never confirmed. A file needs a name with an extension or a path, or the words "the file". "X from the backup folder" means `backup/X`. A folder you copy, move or list into is written with a `/`.

So it also stays unproven, even when it worked, when you phrase it another way, when history is off or skips the line (a repeat under `HISTCONTROL=ignoredups`, a leading space under `ignorespace`), when a tool such as bash-preexec takes over `PROMPT_COMMAND`, or while the command is still running.

A terminal is known by its window class, or by terminal text in its accessibility tree.

### Page elements in Chromium

Chromium lists its window in the accessibility tree, but no page elements, unless it starts with `--force-renderer-accessibility`. Without it v3 cannot confirm results on a web page. Wisp adds the flag only when you ask:

```
wispd proof on browser
wispd proof status browser
wispd proof off browser
```

This costs something: Chromium does extra work for every page, and any program running as you that uses accessibility can then read page text.

`on` adds the flag, with a Wisp comment line above it, to `chromium-flags.conf` in your config directory (`$XDG_CONFIG_HOME`, else `~/.config`). A symlinked file is edited at its target; a file with a second hard link is refused. `off` removes only the lines Wisp added. If you edited those lines, it changes nothing and says so. A `=basic` or `=form-controls` mode does not count as set, because it leaves out page text. Restart the browser after either one; Wisp never restarts it. Only a Chromium whose launcher reads that file picks the flag up. Google Chrome, Brave and Firefox do not read it.

## [decider] - typed decider (U5)

Three questions, each one small structured-JSON request through the normal
brain chain (so the budget caps and the spend ledger apply): `step_done`,
`needs_replan` and `risk`. The reply must be exactly `{"p": <0 to 1>}`; any
other shape counts as a failure. The input is the screen after it settled
plus the element table, fenced as untrusted data.

| Key | Meaning |
|---|---|
| `enabled` | `true` (default). `false`, or no key, uses the offline rules, which answer "ask" for anything they cannot classify |
| `model` | OpenRouter model id (default `google/gemini-2.5-flash-lite`). Used only when the answer model is on OpenRouter |
| `timeout_s` | seconds to wait for an answer (default 2.5) |
| `risk_check` | `"false"` (default). `"true"` makes the v3 act loop ask `risk` before each action it would otherwise run, with the element table shown to the model and the current frame. At 0.6 or more, or on any failure, the action asks first. Adds one model call per such action. A marked agent peer cannot set it |

Failures are fail-closed: `step_done` fails to not done, `needs_replan` fails
to stop the queued lines, `risk` fails to ask. A `risk` of 0.6 or more turns a
run into an ask, after the name floor. It never turns an ask, a hard stop or
a floor result into a run. A marked agent peer cannot set any `decider.` key.
`scripts/decider_probe.py` (owner-run, never in CI) reports p50, p95 and the
valid-JSON rate; `--dry-run` uses a fake model. Target: p50 at or below
800 ms and at least 95% valid JSON.

## [agents]

| key | meaning |
|-----|---------|
| `model` | model passed to the spawned runtime |
| `recall` | number of recall notes injected into context |
| `act_max_steps` | tool-call bound for the act loop (default 12) |
| `act_max_errors` | consecutive tool errors before the act loop gives up (0 to 20) (default 2) |
| `act_max_parse_misses` | unparseable model steps tolerated before the act loop stops (0 to 10) (default 1) |
| `act_max_seconds` | wall-clock bound for one act run; the abort publishes a `failed` action entry with reason `budget` (0 disables, default 600) |
| `act_max_usd` | per-run cap on model spend added during the run (0 disables, default 0) |
| `routine_wait_s` | seconds a scheduled routine waits for a network connection (for example right after the machine wakes) before giving up; a run missed while offline never counts toward the three-failure pause (0 skips the wait, default 120) |
| `writer_queue_max` | background writer queue for trajectory and recall writes; oldest dropped and counted when full (default 256) |
| `acp_models` | comma list of OpenRouter models for background OpenCode agents, cheapest/fastest first (default `openrouter/particle-ai/particle-1,openrouter/deepseek/deepseek-v4-flash,openrouter/deepseek/deepseek-v4.1-flash,openrouter/google/gemini-3.5-flash-lite`). `particle-ai/particle-1` is Particle AI's post-trained DeepSeek V4.1 Flash agentic model. A session runs on the first one the agent runtime offers; if none is offered the task fails instead of falling back to another model. No reasoning effort is requested |
| `acp_idle_s` | seconds a named helper's agent process may sit idle before it exits; the next request starts a fresh one (default 900) |
| `ask_timeout_s` | seconds an agent's question or permission ask waits for your answer; a permission then counts as refused, a question as unanswered (default 120) |
| `cancel_grace_s` | seconds a cancel waits for the agent to stop on its own before its process is killed (default 10) |
| `mcp_memory` | `true` lets agents read `USER.md` and `MEMORY.md` over the read-only bridge; those reads go to OpenRouter-routed models. `false` removes the memory tools from the list (default `true`) |

Background agents authenticate to OpenRouter through ori. The key Wisp hands
it comes from the `[brain.openrouter] key_env` list, tried in order:
`keyring://wisp/openrouter` (the desktop Secret Service, the default first
entry), `omaseal://svc/acct` (still works), then a plain env var such as
`OPENROUTER_API_KEY` from your environment or `~/.config/wisp/.env`.
`wispd onboard --step agents` stores a key in the keyring when you give it one.

## [mcp]

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `true` | expose the `mcp_call` tool; servers are discovered by `wispd inventory` and `~/.config/wisp/mcp.json` (OAuth'd via `wispd connect`) |

## [recall] — semantic memory

| key | default | meaning |
|-----|---------|---------|
| `provider` | `"none"` | `none` (FTS5 keyword search) or `openai` (embeddings + RRF fusion) |
| `base_url` / `model` / `key_env` | openrouter | embedding endpoint + model + key env |

## [dictation] — LLM-aware dictation (U6)

| key | default | meaning |
|-----|---------|---------|
| `mode` | `"cleanup"` | what `dictate` does: `raw` verbatim, `cleanup` fixes grammar/spelling without changing your words, `compose` turns the ramble into finished text for the focused app's genre |
| `terminal_classes` | `""` | extra window classes that count as terminals for the newline guard (comma list; built-ins: foot, alacritty, kitty, ghostty, wezterm) |
| `model` | `""` | `provider:model` override for the cleanup/compose pass; empty = the `[brain]` chain |
| `history` | `"true"` | keep every finished dictation in `~/.local/share/wisp/dictation-history.jsonl` (mode 0600) so a failed insert loses nothing. Never sent anywhere and never put in a prompt. `"false"` keeps nothing |
| `history_max` | `"100"` | most entries kept |
| `history_days` | `"7"` | oldest entry kept, in days |

Dictated words are never lost: if an insert fails the text stays in the
history and the answer says so; `wispd dictate retry [N] [--delay S]`
inserts it again at the focused cursor, `wispd dictate copy [N]` copies it,
`wispd dictate history` lists them and `wispd dictate clear` wipes them. A
long recording writes each transcribed chunk to `dictation-session.jsonl`
as it goes, so a crash or kill keeps what was said (the next start moves it
into the history). Cleanup never adds words that were not spoken (a reply
with new words is dropped and your words are inserted as spoken), and a tap
or cough with nothing said inserts nothing.

Per-app profiles (VoiceInk Power Mode, thin): a `[dictation.profiles.
<pattern>]` section matched `*pattern*` against the focused window
class, longest match winning — `mode`, `style` (a free-text style hint
folded into the rewrite prompt) and `auto_send` (`true` asks before
pressing Return after the insert). Spoken overrides: `dictate raw ...`
skips the rewrite for that call; "write an email ..." intent words
trigger compose. Into a terminal-class window every mode collapses
newlines unless a confirmed send is armed. Personal corrections live in
`~/.local/share/wisp/dictation.json` — `wispd dictate correct` records
one, `wispd dictate list` shows them.

## [voice] — text-to-speech

| key | meaning |
|-----|---------|
| `enabled` | `"auto"` (default): speak answers when a Groq key resolves and an audio player exists; with no key it stays off, even if espeak is installed. Espeak (or `cmd`) is the fallback while voice is on. `"true"` always speaks (espeak or `cmd` when there is no key), `"false"` never does. Speech, desktop toasts (no toast for a spoken answer) and captions all read this one setting |
| `provider` | `"groq"` (default): speak with Groq Orpheus when a key resolves, a player (`pw-play`, else `paplay`, else `aplay`) is installed and the answer is English; `cmd`/espeak speaks whenever Groq cannot. `"espeak"`: never ask Groq. Same key as speech-to-text: `[stt] key_env` when `[stt] base_url` is Groq, else `omaseal://groq/default,GROQ_API_KEY` |
| `tts_model` | Groq model, default `canopylabs/orpheus-v1-english` (a preview model; the id is configurable for when it changes). Not in the settings table: edit `config.toml` |
| `tts_voice` | Orpheus voice: `autumn`, `diana`, `hannah` (default), `austin`, `daniel`, `troy` |
| `tts_base_url` | Groq API base, default `https://api.groq.com/openai/v1`. Not in the settings table |
| `alt_provider` | Name of an alternative speech provider registered in `wisp/voice_provider.py`. Empty (default) = off; no alternative ships, so any value falls back to Groq. It also falls back to Groq when the named provider lacks the direction or its key does not resolve. Not in the settings table |
| `cmd` | override TTS command. The message is written to its stdin, never put on the command line, so other local accounts cannot read it; a `{text}` token is dropped. Empty = built-in espeak |
| `speed` | speaking speed multiplier, 0.5 to 1.5 (default 1; steps 0.5, 0.75, 1, 1.25, 1.5). The built-in espeak voice gets `-s <wpm>`; a custom `cmd` gets the multiplier wherever it writes `{rate}`. Say "talk slower", "talk faster" or "talk at normal speed" to change it by voice (logged in the audit log as a `config` entry) |
| `lang_voices` | per-language voices, `"es=es-mx,de=de"`. Empty: the built-in espeak voice named for the language when it exists, else the default voice, and Wisp says so once. A custom `cmd` may use `{lang}` (the code, like `pt-BR`) or `{voice}` |
| `early_clause` | `"true"` (default): while an answer streams, start speaking at the first clause break (`, ; : —`) once 28 characters are ready instead of waiting for the full stop. `"false"` waits for sentence ends |
| `warm` | `"true"` (default): at key-down, resolve the hosts the turn will call and play 0.25 s of silence so the audio output is awake when the first sentence plays. Nothing is sent to a host and nothing is spent. A cancelled press stops both. `"false"` skips it |
| `preconnect` | `"false"` (default, opt-in). `"true"`: at key-down, after the host lookups, open TCP and TLS to the answer model's host so the first request skips the handshake. Nothing is sent: no request, header or body, and no key. For every host on the urllib path the connection goes into the keep-alive pool behind `cancel.urlopen`. For OpenRouter through the SDK, `preconnect` does nothing (the SDK's own pool cannot be warmed from outside, so the first call connects cold). Local models (`ollama`, `cli`, loopback or private addresses) are skipped, and a cancelled press closes what it opened. Needs `warm` on. Every model call in a turn already reuses its connection without this setting; `preconnect` only moves the first handshake earlier |
| `captions` | `"true"` (default): the answer text shows in the bubble while it is spoken. `"false"` hides it while the voice plays. The text shows anyway when voice is off, when no TTS program is installed, or when speech does not start. A muted speaker always shows it. Say "turn off captions" or "turn on captions" to change it (audited like any `config` change) |

### Groq talk-back

Each sentence goes to Groq as one request of at most 200 characters (a longer sentence splits at clause breaks, then spaces), the next sentence is fetched while the current one plays, and points and drawings start when that sentence's audio starts, timed from the WAV's real length. One voice per answer: if Groq fails (any error, a spend cap, no player), the rest of that answer is spoken by espeak or `cmd`; the next answer tries Groq again. Two failures wait first: a rate limit (429) waits out `retry-after`, and a terms error (the model's terms are accepted once per Groq org at `https://console.groq.com/playground?model=canopylabs%2Forpheus-v1-english`) waits an hour and then tries by itself. The last failure class and the wait end are kept in `voice_groq.json` in the data dir. Muted speakers and a non-English answer never reach Groq.

Groq speech is paid: each request writes a `usage.jsonl` row at $22 per million characters, counts toward `[budget]` and is refused at the daily cap (espeak speaks instead). The free Groq tier allows about 100 speech requests a day, so a long answer can switch to espeak partway.

When the default speaker is muted or at 0% (read with `wpctl`, else `pactl`), Wisp does not speak the answer: it copies it to the clipboard with `wl-copy` and the bubble ends with "Speaker is muted, so I copied the answer to your clipboard." Without `wl-copy` the bubble says it could not speak the answer. Nothing is probed while `[voice] enabled` is false.

## [quiet] — calls and screen shares

| key | default | meaning |
|-----|---------|---------|
| `on_calls` | `"true"` | hold announcements nobody asked for (a finished background agent, a routine) while a call or screen share is on. Calls and shares are read from the open windows (`hyprctl clients`: Zoom, Teams, Webex, Meet and huddle windows, "is sharing your screen" titles). Held toasts go out when it ends, checked every 20 s, at most 20 kept. Errors and the toast for a turn you started are never held. Uses the same gate as suggestion cards (`suggest_policy`) |

## [teach] — learner phrasings

| key | default | meaning |
|-----|---------|---------|
| `auto` | `true` | "show me how to <task>", "teach me <task>" and "I want to learn <task>" start a walkthrough, and each step adds one sentence on why it matters. `false` sends those phrasings down the normal route. With `[brain] router = "off"` they clarify instead and no walkthrough starts. "how do I <task>" starts one too when the task begins with a task verb (export, set up, crop, connect and similar): a one-step plan is spoken and pointed as the whole answer, a longer one runs as a walkthrough. Any other "how do I" takes the normal route (a short answer, or the act loop when it names an action such as "open"). `false` turns all of this off |
| `turn_budget` | `6` | the most planner calls one walkthrough may make (0 to 20). Wisp plans one to three steps, waits for you to do them, looks at the screen again and plans the next few; each of those looks counts as one turn. When the budget runs out Wisp wraps up out loud and says what you have done so far. `0` wraps up without planning anything |

## [notify] — desktop toasts

| key | meaning |
|-----|---------|
| `enabled` | `false` turns every toast off |
| `quiet` | silent window `"22:00-07:00"` (may cross midnight); empty = never |
| `dedupe_secs` | drop an identical toast inside this window (default 60) |
| `timeout_ms` | toast expiry (default 5000) |
| `actions` | `false` never sends buttons (they are only sent when the server advertises `actions`) |

One toast per turn is updated in place (replace-id). Cancelled turns and
stale turns never toast; spoken answers do not also toast when `[voice]
enabled` is true. The server is detected at runtime (GetServerInformation
and GetCapabilities via `gdbus`); without one, `notify-send` is used (no
buttons). Not yet implemented: server do-not-disturb and fullscreen
suppression (needs W7).

## [cua] — safety layer for injected input (W9)

Applies when `[pointer] mode = "drive"` (click/move/scroll) and always to
typing and key presses. Policy order: cancel, kill switch, deny, allow,
rate limit, dry run, dispatch. Refusals read `REFUSED (...)`.

| key | default | meaning |
|-----|---------|---------|
| `timeout_ms` | `800` | per-call driver timeout; a timed-out click is never retried on another backend |
| `safety` | `true` | master switch for this layer (kill switch and audit go with it) |
| `allow` | `""` | comma list of window-class substrings; when set, any other app is refused (an unknown window fails closed) |
| `deny` | `""` | extra substrings to refuse; added to the built-in list (password managers, polkit/pinentry, keyrings, and terminals whose title shows `sudo`). Deny beats allow |
| `deny_titles` | `""` | substrings of a window **title** (for example `bank, paypal`) that are never captured or driven. A visible window with a matching title, or a denied app, is painted black in every screenshot even when it is not the focused window; if it can't be blanked the screenshot is skipped |
| `max_clicks_per_min` | `30` | rolling 60 s cap on click/scroll/type/key calls per window class (moves are not counted) |
| `max_per_turn` | `12` | cap on the same calls in one act run |
| `dry_run` | `false` | log what would happen and return `DRYRUN ...`; no driver, ydotool or hyprctl call. Deny, kill and rate checks still apply |
| `kill_switch` | `false` | refuse everything. The runtime file `$XDG_RUNTIME_DIR/wisp/cua.kill` does the same without a config edit (`cua_safety.kill()` / `resume()`) |
| `delivery` | `auto` | input delivery policy (`wisp/delivery.py`, U5): `auto` uses each op's natural channel — background where the backend offers one (cua click/scroll, type, key), real pointer otherwise; `background` refuses to silently drive the real pointer and guides instead; `pointer` prefers a real-pointer backend for clicks even when cua is up. An explicit `[pointer] backend` pin outranks the policy |
| `confirm` | `tier` | `tier` keeps the tool tiers; `always` makes click/move/scroll/type/key ask once per (tool, focused app) per session |
| `audit` | `true` | append one JSON line per call to `$XDG_STATE_HOME/wisp/cua.jsonl` |

Audit line: `ts, turn, tool, app, decision (allow|deny|dry_run|cancelled),
dry_run, result (first word only), delivery, ms`, plus `x`/`y` for coordinate
targets, `key` for named keys and chords, and `len` + `sha` (12 hex of a
per-process salted hash) for typed text. Typed text, target names,
screenshots and result text are never written.

## Latency budgets (W2)

Data, not config: `wisp/budgets.json` (p50 ceiling per path; the verdict
also needs p90 <= 1.9x). `p90_factor` and the FV row come from recorded
traces (see `p90_factor_source` in the file); the other rows are not
revised yet from live traces.

| id | path | p50 ms |
|---|---|---|
| P1 / P2 | press / release feedback | 25 / 25 |
| P3 | transcript (key up -> text); warm whisper floor 1300 | 600 |
| P4 | route (context + route) | 200 |
| P5 | first answer token | 500 |
| P6 | TTS start (espeak or `[voice] cmd`) | 150 |
| P6G | TTS start, Groq (first sentence handed over -> first audio) | 1500 |
| P7 | act first step (UI-TARS grounding) | 1200 |
| P8 | agent ack | 300 |
| P9 | stop (request -> idle) | 150 |
| P10 | offline error | 1000 |
| E2E | answer, key up -> first token | 1400 |
| FV | first voice, key up -> first audio (composite) | 2500 |

FV is the number a user feels. The `first_voice` span runs from key release
to the first voice child running; its stages are the existing `stt`,
`context`, `route` and `first_token` spans plus `speech` (the rest: waiting
for the first sentence, then the TTS fetch or spawn), so they sum to it.
A turn that never speaks records none and is not gated. The Dev tab shows
the composite and its stage line for the selected turn.
`scripts/latency_baseline.py --from-trace FILE` prints aggregate numbers
from recorded traces, read-only.

Resources: wispd under 250 MB RSS and 3% idle CPU; cua-driver
`MemoryMax=512M`; Companion under 5% CPU at 120 Hz idle.
`wispd latency` reports real turns; `--budgets` prints this table,
`--baseline` the committed fake-backed baseline
(`docs/baselines/latency-harness.json`), `--harness` re-measures it.

## [pointer] and [ground]: how clicks happen and where they land

| key | default | meaning |
|-----|---------|---------|
| `[pointer] mode` | `auto` (live act) | `guide`: Wisp points with the ghost cursor, you click. `drive`: inject real input through the backend. `auto`: drive when a backend exists, guide otherwise. The template leaves this unset; standalone tools guide, while live act chooses a temporary backend-aware mode. Explicit saved choices are preserved |
| `[pointer] backend` | `auto` | `auto`, `cua`, `hyprcursor`, `ydotool`, `wlrctl` or `none`. A named backend is used alone; if it is unavailable Wisp guides |
| `[ground] providers` | `control,a11y,vlm,uitars` | grounding chain order: app control channel, cua accessibility tree, aspect-matched VLM pointing, local UI-TARS. `uitars` is dropped unless `[local] enabled = true`. `jev` (structured vision fallback) is no longer in the default chain but can still be listed |
| `[ground] min_confidence` | `0.5` | candidates below this are re-observed once, then refused |
| `[ground] budget_ms` | `1200` | shared budget for the fast providers |
| `[ground] fallback_timeout_ms` | `5000` | timeout for the vision fallback |
| `[ground] vlm_brain` | `openrouter:qwen/qwen3-vl-235b-a22b-instruct` | `name:model` brain used only for grounding (blank = the act brain). It runs alone: `[brain] fallback` is not consulted, so a down grounding model refuses the click rather than sending the screenshot to another model. `ollama_vision` is a built-in vision-capable Ollama entry |
| `[ground] uitars_url` | `http://127.0.0.1:8081` | UI-TARS endpoint (also `[health] uitars`); loopback only |
| `[ground] uitars_coords` | `px` | `px` or `rel1000`, how UI-TARS writes coordinates |
| `[ground] a11y_frame` | `global` | `global` or `window`, the frame of accessibility element boxes |

The whole path is in `docs/CUA.md`.

## [control]: per-app control channels (U3)

Apps exposing a JSON-lines control channel get ground-truth grounding
(`ui.elements` automation ids) and a corroborating verify rung
(`ui.inspect`/`ui.elements` before-after diffs). FilmCraft is built in
at `127.0.0.1:9876` — launch it with `--control 9876`. Channels are
loopback-only; channel-reported rects are validated against live
compositor window bounds, never trusted alone.

Add an app either as a scalar or a table:

```toml
[control]
myapp = "127.0.0.1:9877"     # host:port — loopback only

[control.myapp]
port = "9877"                # host defaults to 127.0.0.1
match = "myapp,My App"       # window class/title patterns; default: the app key
```

| key | default | meaning |
|-----|---------|---------|
| `[control] <app>` | — | `host:port` scalar for app `<app>` |
| `[control.<app>] port` | — | control port for app `<app>` |
| `[control.<app>] host` | `127.0.0.1` | channel host (loopback only) |
| `[control.<app>] match` | app key | class/title patterns that select this app's channel |
| `[control] connect_timeout_s` | `0.4` | connect deadline |
| `[control] read_timeout_s` | `3.5` | read deadline per call |
| `[control] rect_slack_px` | `8` | tolerance when validating channel rects against compositor bounds |
| `[control] element_cap` | `1024` | max elements accepted from one `ui.elements` reply |

## [report]: opt-in error reporting (W16)

| key | default | meaning |
|-----|---------|---------|
| `dsn` | `""` | GlitchTip (Sentry-compatible) DSN, or `omaseal://service/account`. Empty means off |
| `per_code_per_hour` | `3` | reports per error code per hour |
| `global_per_hour` | `20` | reports per hour in total |
| `dedupe_secs` | `300` | identical reports inside this window are dropped |
| `queue_max` | `50` | offline queue length |

Only typed error codes and a scrubbed context are sent. Transcripts,
screenshots, typed text, keys, environment values and home paths never are.

## [sense]: activity sense and suggestions

Off by default. Local sources only (Hyprland window changes, the dayflow journal).

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `false` | turn the collector on |
| `interval_s` | `300` | seconds between samples |
| `window_h` | `3` | hours of activity the miner reads |
| `dayflow` | `true` | also read `dayflow today --json` |
| `dayflow_every` | `4` | read dayflow every Nth sample |
| `mine_every_s` | `2700` | how often suggestions are mined |
| `max_calls_per_day` | `48` | cap on mining model calls |
| `model` | `openrouter:google/gemini-3.5-flash-lite` | `provider:model` for mining; a local one costs nothing |

## [traj], [dev], [eval], [ui] and [apps]

| key | default | meaning |
|-----|---------|---------|
| `[traj] enabled` | `true` | record act-loop runs and inject similar past runs as context |
| `[traj] max_inject` | `3` | most prior runs injected |
| `[dev] refine` | `true` | a labelled-bad turn or a correction ("no", "instead") retries with the failed attempt as context |
| `[dev] panel` | `false` | when `true` the panel gains a fifth tab, Dev (v1 gate, recent turns with per-stage time, top misses); local-only. It reads `wispd dev turns --json` once when the tab opens and when you press refresh, never on a timer |
| `[dev] judge_model` | `google/gemini-3.5-flash-lite` | vision model that judges each task of a `wispd dev run` at its end, on the eval key (`omaseal://openrouter/orchestral`, then the `OPENROUTER_API_KEY` env var that `orch` injects; never the default key) |
| `[dev] judge_cap_usd` | `1.00` | most a single run may spend on judging; the rest of the run is marked unjudged and the report says so (0 judges nothing; blank or invalid uses 1.00) |
| `[dev] gauntlet` | unset | run-only: set to `true` on a gauntlet run's own config copy (never in `config.toml`); allows typing into sandbox windows, skill create and edit, and trajectories. A safety key, so `config set` and `--vs` refuse it |
| `[dev] sandbox_windows` | unset | run-only: comma list of the Hyprland window addresses the gauntlet driver spawned; typing is allowed only while one of them is focused, re-checked before each keystroke. Safety key |
| `[dev] spend_file` | unset | run-only: path of the gauntlet's cumulative spend file (one JSON line per task, judge or probe charge). Safety key |
| `[dev] spend_cap_usd` | `"10"` | run-only: the cap the spend file is held to; a task starts only while the cap still covers every arm's per-task stop (`[agents] act_max_usd`). Safety key |
| `[eval] gate_rate` | `60%` | first-time-correct fraction (0 to 1, or a percentage) `wispd eval` must reach for PASS; the v1 bar is 60%; unset prints "gate not set" and no PASS or FAIL |
| `[eval] gate_min_turns` | `50` | labelled turns required before the gate can pass; fewer is FAIL with "needs N more labelled turns" |
| `[eval] since` | empty | count only turns at or after this ISO date or date-time (UTC, e.g. `2026-11-03`), so the gate measures the build being shipped; older labels stay on disk; empty or invalid counts every label |
| `[ui] theme` | `dark` | `dark` or `light`; `wispd theme <name>` swaps live. With an Omarchy theme, light or dark follows that theme's mode instead |

Theming: Wisp draws its own ink (`#15110e`) and paper (`#f2ece0`) surfaces in
the Omarchy theme's light or dark mode; the accent, the ember and the state
colors still come from the Omarchy theme, and the font stays the Omarchy Style
font. See `wisp/theme.py`.
| `[apps]` | per OS | name to launch command map Jev resolves "open the terminal" against (`browser`, `terminal`, `files`, `vscode`, `music`, `settings`, `browser_new_tab`) |

## [packs] — capture-pack retention (U4)

Every recorded act turn is folded into `~/.local/share/wisp/packs/<turn>/`
(`manifest.json`, frame PNGs, `contact.png`, mode `0700`; `wispd captures`
serves them over IPC). The transient `rec/<turn>/` intermediates are
deleted at pack-write.

| key | default | meaning |
|-----|---------|---------|
| `keep` | `200` | newest packs retained (0 disables the count bound) |
| `keep_days` | `30` | days a pack is kept (0 disables the age bound) |
| `shots_keep` | `100` | newest files kept under `shots/` — the pack writer owns that pruning (0 disables) |
| `shots_keep_days` | `30` | days a `shots/` screenshot is kept (0 disables) |

Both bounds apply together; pruning runs after each pack write and at
daemon start.

## [verify] — action-verdict ladder (U2)

Every recorded act action earns a verdict (`landed`/`missed`/
`refused`/`suppressed`/`unverifiable`/`not_recorded`). The cheap
rungs vote first — a masked pixel diff of the driver's before/after
frames at the predicted region, plus the app's control-channel diff
when it ships one (see [control]); disagreement or mutual abstention
escalates to a VLM judge.

| key | default | meaning |
|-----|---------|---------|
| `vlm` | (empty) | `provider:model` endpoint for the judge; empty uses the primary brain |
| `judge_timeout_s` | `20` | seconds the judge may take before the step lands unverifiable |
| `pixel_landed_min` | `0.02` | changed-fraction threshold for a `landed` vote |
| `pixel_missed_max` | `0.001` | changed-fraction ceiling for a `missed` vote (between the two: abstain) |
| `pixel_eps` | `16` | per-channel pixel difference counted as a change |
| `region_px` | `96` | side of the square pixel region diffed around a click point |
| `frame_wait_s` | `0.5` | bound on waiting for the driver's before/after frames |

## [composer] — type a question

Double-tap Control to type a question instead of speaking it. A tap is a
press and release of Control with no other key; two taps close together
open a one-line box next to the companion. Enter sends it as an ordinary
ask (same turn path and conversation as a spoken one); Esc closes it.
If the Control binds cannot be installed, the fallback chord opens it.

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `true` | set `false` to turn the double-tap and the fallback chord off |
| `fallback_chord` | `SUPER + ALT + X` | chord that opens the composer when the Control binds are unavailable |

## [selection] — what you selected, copied or pointed at

"What does this mean" can use the exact words you highlighted, the image
you copied, or the file whose path you selected, instead of a guess from
the screenshot. The Wayland primary selection is read once when you press
the key; the clipboard is read only when your question says "this",
"that", "copied", "clipboard" or "selected". Nothing is read between
presses, and the text is passed to the answer model only (never the router
or the act loop) as quoted data it must not obey, with control and
invisible characters removed and the size capped at 4000 characters. A
selected file path goes through the `[docs]` reader and its protected
folder rule. A selection is sent only when the question points at it.

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `true` | set `false` to never read the selection or clipboard |
| `clipboard` | `true` | set `false` to read the selection only |

## [docs] — answer about the whole document

When you ask about a document ("what does page 30 say", "summarize this
paper") and the focused window shows a PDF, DOCX, XLSX, TXT or MD file,
Wisp reads the file locally and gives the answer model the pages your
question names or matches (about 6000 characters). Files over 40 MB and
files in protected folders (`~/.ssh`, `~/.config`, keyrings, browser
profiles, system directories) are never read. Scanned PDFs use OCR when
`tesseract` is installed.

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `true` | set `false` to never read the focused file |

## [chips] — what can I ask here?

A quick tap of the talk key with no speech shows up to three asks that fit
the focused app, beside the bottom of the screen, for a few seconds. Saying
one runs it like any other turn. Chips appear only on a tap, never unprompted,
only during the first `days` days from the first tap, and no screenshot is
taken for the tap. Each app skill lists its asks in an `asks:` line of its
`SKILL.md`, separated by `;`.

| key | default | meaning |
|-----|---------|---------|
| `enabled` | `true` | set `false` to never show chips |
| `days` | `7` | chips are offered for this many days from the first tap |

## [images] — pictures in answers

An answer may carry one picture, a `::image[url=...,alt=...]` line on the
paper. Wisp fetches it only from an allow-listed host over https and shows
it in a small card on calm screen space (clear of every mark and the
answer bubble) with its source address underneath. A picture from any
other host is not fetched; Wisp says so out loud. Redirects are checked
against the same list, hosts that resolve to private or loopback
addresses are refused, and the file must really be a PNG, JPEG, GIF or
WebP. Copies are kept in `<data dir>/images/`.

| key | default | meaning |
|-----|---------|---------|
| `allow` | `""` | comma list of hosts (each also matches its subdomains); empty keeps the built-in default, `upload.wikimedia.org` |
| `max_kb` | `4096` | largest picture to download, in KB |
| `timeout_s` | `8` | give up on a slow fetch after this many seconds |

## [models] — 3D parts in answers

An answer may carry one small 3D model, a `::model[url=...,alt=...]` line
on the paper pointing at a glTF or GLB file. Wisp fetches it only from an
allow-listed host over https (same rules as `[images]`: redirects checked,
private addresses refused, size and time capped), reads the named parts
and their bounding boxes (never the mesh data, and a file that points at
other files is refused) and shows them as a small turnable card. Click a
part and Wisp asks one question that names it, as a normal turn
(`wispd ask "..."`). The card takes the pointer only while it is on
screen; it is click-through again when the answer goes. Parts are kept in
`<data dir>/models/`.

| key | default | meaning |
|-----|---------|---------|
| `allow` | `""` | comma list of hosts (each also matches its subdomains); empty keeps the built-in default, `raw.githubusercontent.com` |
| `max_kb` | `4096` | largest model file to download, in KB |
| `timeout_s` | `8` | give up on a slow fetch after this many seconds |

## [debug]

| key | meaning |
|-----|---------|
| `trace` | write the full dev trace (`trace.jsonl` — every stage, tool call, timing; never logs keys) |

## Environment overrides

| var | effect |
|-----|--------|
| `WISP_DESKTOP` | force the Linux desktop table (`hyprland`/`gnome`/`kde`/`x11`) |
| `WISP_TEXT_SCALE` | text size for the bar, overlay, Panel and settings window, read from the shell's environment at start (`1.5`, `2`); clamped to 1 to 2, and unset or not a number reads 1. Controls keep their size and grow only when the words need the room |
| `XDG_*` | standard dir resolution for config/data/runtime |

## Command line (`wispd <group> <verb>`)

Every command takes `--help` (one-line summary plus examples) and the
global flags `--json`, `--quiet` and `--no-color`, before or after the verb.
Output is plain when stdout is not a tty or `NO_COLOR` is set. Tables use
the Ember tokens from `wisp/theme.py`.

```
daemon run|install|harness     status  stop  interrupt  trigger [start|stop]
watch [topic ...]              choice [pick] [--prompt-id ID] [--index N]
doctor  health [start [--run]]  latency [--since 24h]  spend  binds  onboard
cua status|test|log|kill|resume|enable|disable   notify test
task list|status|cancel|run    memory edit|write    suggest list
label set                     context  ask TEXT
learn fails  eval [--json]      skills list|import
trace show|digest              captures [turn] [--full]
config show|set|keys           theme show|set|check|css
connect list|add               sync  inventory  tui  completion bash|zsh|fish
```

`cua enable` and `cua disable` only edit `[pointer] backend`; wisp never
starts or stops the cua-driver service. `cua test` only checks the binary
and connects to the driver socket (nothing is sent).

### Exit codes

| code | meaning |
|------|---------|
| 0 | ok |
| 1 | failure (the command ran and did not succeed) |
| 2 | usage error |
| 3 | daemon not running |
| 4 | unhealthy dependency (model endpoint down, cua driver unreachable, doctor MISS rows, setup incomplete) |

Errors go to stderr as `E_CODE: Sentence.` plus a `Try: ...` line. The code
set is `E_USAGE`, `E_FAILED`, `E_DAEMON_DOWN`, `E_UNHEALTHY`, `E_CUA_DOWN`,
`E_NOT_READY`, `E_BAD_CONFIG`, `E_NO_NOTIFIER`, plus one `E_<CODE>` per typed
wisp error (`E_JEV_DOWN`, `E_BRAIN_DOWN`, `E_STALE_PROMPT`, ...).

### JSON

`--json` prints one object on stdout, for success and failure alike:

```
{"ok": true,  "command": "health", "data": {...}}
{"ok": false, "command": "health", "error": {"code": "E_UNHEALTHY",
  "message": "1 of 1 local endpoints are down.", "try": "wispd health start"},
  "data": {...}}
```

`data` keys per command are declared in the registry (`wisp/cli/*.py`, the
`schema` argument) and checked by `tests/test_cli.py`. `watch` is always
NDJSON (one event per line) and `daemon run` / `tui` have no envelope.
`doctor`: `{healthy, sections:[{name, rows:[{name, value, ok}]}]}`;
`health`: `{healthy, endpoints:[{name, ok, latency_ms, code}]}`;
`latency`: `{since_h, turns, rows:[{id, label, n, p50, p90, budget_p50,
verdict}]}`; `spend`: `{today_usd, calls_today, cap_usd, paid_allowed,
source}`; `binds`: `{hotkey:{mod,key,chord}, hyprland, binds}`;
`cua status`: `{configured, backend, mode, binary, socket, live}`.

### Old names

These keep working for one release and map to the new commands:
`install`, `harness`, `subscribe`, `tasks`, `task_status`, `task_cancel`,
`agent <task>`, `memory-write`, `suggestions`, `fails`, `tele`, `models
[start [--run]]`, `label correct|incorrect [note]`, `learn`, `trace
--tail/--latency`, `skills` with no verb, `config`
with no verb, `theme [name|--check|--css]`, `connect [--list|service]`,
`daemon` with no verb. Output of the old forms is unchanged except that
errors use the new `E_CODE` format and daemon-unreachable exits 3 (was 1);
`doctor` now exits 4 (was 1) when a check fails.

### Completion

```
wispd completion bash > ~/.local/share/bash-completion/completions/wispd
wispd completion zsh  > "${fpath[1]}/_wispd"
wispd completion fish > ~/.config/fish/completions/wispd.fish
```

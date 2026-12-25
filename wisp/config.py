import json
import os
import pathlib
import stat
import subprocess
import tempfile

HOME = pathlib.Path.home()
def _platform_dirs():
    from . import platform as _p
    return _p.dirs()

CFG_DIR, DATA_DIR_P, RUN_DIR_P = _platform_dirs()
CFG_FILE = CFG_DIR / "config.toml"
ENV_FILE = CFG_DIR / ".env"
DATA_DIR = pathlib.Path(
    os.environ.get("XDG_DATA_HOME", DATA_DIR_P.parent)) / "wisp"
CORRECTIONS = DATA_DIR / "corrections.jsonl"
DECISIONS = DATA_DIR / "decisions.jsonl"
_xdg_rt = os.environ.get("XDG_RUNTIME_DIR")
RUN_DIR = (pathlib.Path(_xdg_rt) / "wisp") if _xdg_rt else RUN_DIR_P
LEVEL_FILE = RUN_DIR / "level"
STATE_FILE = RUN_DIR / "state.json"
SOCK_FILE = RUN_DIR / "wispd.sock"
SESSION_FILE = DATA_DIR / "session.jsonl"
TASKS_FILE = DATA_DIR / "tasks.jsonl"
TASK_LOGS = DATA_DIR / "tasks"
                                                                       
                                                                       
NOTES_DIR = pathlib.Path(
    os.environ.get("XDG_STATE_HOME",
                   str(pathlib.Path.home() / ".local" / "state"))) / "wisp" / "notes"
HARNESS_FILE = CFG_DIR / "harness.json"
WHISPER_HOME = HOME / "src" / "whisper.cpp"
WHISPER_BIN = WHISPER_HOME / "build" / "bin" / "whisper-cli"

                                                                      
JEV_ENDPOINT = os.environ.get(
    "WISP_JEV_ENDPOINT", "https://openrouter.ai/api/alpha/decisions")
CHAT_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"

DEFAULT_ENGINE = "v2"

DEFAULT_CONFIG = """\
[hotkey]
# Super + D = push-to-talk. mod is a Hyprland modmask token (SUPER, ALT,
# SHIFT, CTRL) or a keysym like ALT_R (multi-key bind, side-specific).
mod = "SUPER"
key = "D"

[audio]
seconds = 60
# whisper.cpp model filename under ~/src/whisper.cpp/models/
whisper_model = "ggml-small.en.bin"
# small.en is English only; for other languages use a multilingual model
# such as ggml-small.bin (or the hosted speech service).

[browser]
# watchable browser lane (B14): "off" or "extension". The extension in
# browser-extension/ connects through native messaging (wispd browser
# install-host) and works in a tab group beside yours; see
# docs/BROWSER_LANE.md
lane = "off"
# loopback port an older unpacked extension polls
port = 47315

[agent]
model = "typesafe/jev-1.13"
# OpenRouter chat model for the answer route — must accept image_url
# content parts (vision-capable) for screen-aware answers.
answer_model = "google/gemini-3.5-flash-lite"
# number of prior turns fed back as context for follow-ups
session_turns = 8
# attach a screenshot to answer-route calls when true
screenshots = true
# Numeric risk gate — Jev scores ~0-2 but overshoots (a launch scored
# 1.6). Default 9 sits above the band: effectively only extreme risk
# blocks. Real protection is the denylist + allow_shell + confirm tier.
risk_threshold = 9
confidence_instant = 0.95
confidence_ambiguous = 0.8
# runaway guards: max simultaneous agent tasks + per-task lifetime
max_concurrent = 3
task_timeout_s = 1800
# autonomy mode for the act loop's confirm policy (wisp/policy.py):
# autonomous runs reversible steps free and batch-confirms irreversible
# ones; guided confirms reversible steps too; always_ask confirms all
autonomy = "autonomous"

[router]
# Turn-type router (wisp/turn_router.py): rules decide act / teach /
# answer / agent first. Only when the rules cannot tell is ONE small model
# asked, at the start of the turn, never between steps of a running job.
# Blank (default) = never ask a model. Example:
# ambiguity_model = "openrouter:nvidia/nemotron-3.5-lightning"
ambiguity_model = ""
ambiguity_timeout_s = "1.5"

[grader]
# End-of-task grader (wisp/grader.py): after a task finishes, off the
# critical path, one model grades the run and a lesson is logged to
# grades.jsonl. Blank model = [agent] model.
enabled = "false"
model = ""

[sense]
# Passive activity sense + proactive suggestions. Off by default —
# opt in. Sources are local: hyprctl window deltas + dayflow journal.
enabled = false
interval_s = 300
window_h = 3
# pull `dayflow today --json` block tail every Nth tick
dayflow = true
dayflow_every = 4
# mining cadence + spend cap; model is any "provider:model" the brain
# supports — e.g. ollama:gemma3:27b for zero-marginal-cost local mining
mine_every_s = 2700
max_calls_per_day = 48
model = "openrouter:google/gemini-3.5-flash-lite"

[pointer]
# With mode unset, tools guide; live act turns use auto when a backend exists.
# Set guide explicitly to keep the ghost cursor even during live act turns.
# guide = Wisp points with the ghost cursor, you click.
# drive = inject real clicks via the detected backend.
# auto  = drive when a backend exists, guide otherwise.
# mode = "auto"
# auto | cua | hyprcursor | ydotool | wlrctl | none — auto prefers a
# live cua-driver daemon (background virtual-pointer clicks on native
# Wayland — needs the cua-hyprland plugin + CUA_DRIVER_RS_ENABLE_WAYLAND=1
# on the daemon), then hyprcursor/ydotool, then wlrctl. A named backend
# is used alone: if it is unavailable wisp guides instead.
backend = "auto"

[keys]
# Keyboard submap while a turn acts or waits (wisp/keys.py): Esc stops,
# Enter confirms, number keys choose. "false" leaves the keyboard alone.
submap = "true"

[cua]
# cua-driver client (wisp/cua.py). Per-call timeout; a click that times
# out is reported as failed and never retried on another backend.
timeout_ms = "800"
# Safety layer (wisp/cua_safety.py) around every injected click/move/
# scroll/type/key. Built-in deny: password managers, polkit/pinentry
# prompts, terminals whose title shows sudo. allow/deny = comma lists of
# window-class substrings (deny wins; a set allow list fails closed).
safety = "true"
allow = ""
deny = ""
max_clicks_per_min = "30"
max_per_turn = "12"
dry_run = "false"
kill_switch = "false"
confirm = "tier"
audit = "true"
# Input delivery policy (wisp/delivery.py, U5): "auto" takes each op's
# natural channel — background where a no-cursor path exists (DOM/JS
# dispatch, cua virtual-pointer clicks, typing, wheel scrolls, Hyprland
# window ops), real-pointer escalation for pixel clicks/moves on
# ydotool-class backends. "background" never touches the real cursor —
# a pointer-only op degrades to the ghost cursor instead of injecting.
# "pointer" prefers the real pointer (auto order skips the
# background-only cua backend for clicks). The actual channel is
# recorded per call in the audit log and action stream.
delivery = "auto"

[ground]
# UI grounding adapter (wisp/grounding.py, W13): click/move target name ->
# screen point. Chain order; control = the app's own control channel
# (wisp/control.py — apps registered under [control], FilmCraft first),
# a11y = cua get_window_state tree (when the driver is up), vlm =
# aspect-matched single-image pointing through the configured brain,
# uitars =
# local llama-server (loopback only, screenshots never leave the box;
# only with [local] enabled = true). `jev`, the Decision-Agent patch
# fallback, is no longer in the default chain (it is not a click
# finder) but can still be named here; WISP_JEV_ENDPOINT points it at a
# structured-grounding endpoint.
providers = "control,a11y,vlm,uitars"
# candidates below this are re-observed once, then refused (never clicked)
min_confidence = "0.5"
# shared budget for the fast providers (P7: act first step 1.2 s)
budget_ms = "1200"
# the slow vision fallback gets its own timeout
fallback_timeout_ms = "5000"
# a different brain for grounding only, as "name:model" (blank = the act
# brain). It runs alone: [brain] fallback is not consulted, so a down
# grounding model refuses the click instead of trying another model.
# Local vision example: "ollama_vision:qwen2.5vl:3b-q8_0"
# Default from the grounding bake-off (docs/ACCURACY.md): first-try accuracy,
# then median latency, then cost. Blank = the act brain.
vlm_brain = "openrouter:qwen/qwen3-vl-235b-a22b-instruct"
# uitars_url = "http://127.0.0.1:8081"   # default: [health] uitars or this
# uitars_coords = "px"                    # px | rel1000
# a11y_frame = "global"                   # global | window (element frames)

# Per-app control channels (wisp/control.py, U3/KTD3): apps exposing a
# JSON-lines control port get ground-truth grounding + a corroborating
# verify rung. FilmCraft is built in at 127.0.0.1:9876 (launch it with
# `--control 9876`). Add another app's channel under [control]:
# [control]
#   myapp = "127.0.0.1:9877"            # host:port — loopback only
# or a table for port + optional host + class/title match patterns:
# [control.myapp]
# port = "9877"                         # host defaults to 127.0.0.1
# match = "myapp,My App"                # default: the app key
# connect_timeout_s / read_timeout_s under [control] bound the socket.

[traj]
# episodic memory for the act loop: every run is recorded and similar
# prior runs (paths + wrong branches) are injected as context.
enabled = true
max_inject = 3

[packs]
# Capture packs (wisp/packs.py, U4): one packs/<turn>/ dir per recorded
# act turn — manifest.json, frame PNGs, contact.png. Mode 0700;
# keyboard args persist only as a salted-HMAC hash. Retention keeps the
# newest `keep` packs AND drops any older than keep_days — both bounds
# apply, 0 disables that axis. The pack writer is also shots/'s pruning
# owner: the screenshot tool's files age out on the same count+age
# policy via shots_keep/shots_keep_days (set 0/0 to keep them forever).
keep = "200"
keep_days = "30"
shots_keep = "100"
shots_keep_days = "30"

[docs]
# Answer about the whole document (wisp/docread.py): the focused PDF,
# DOCX, XLSX, TXT or MD file is read locally and the relevant pages go
# to the answer. Never from protected folders; false turns it off.
enabled = "true"

[chips]
# "What can I ask here?" (wisp/chips.py): a quick tap of the talk key, with
# no speech, shows up to three asks that fit the focused app, for the first
# `days` days of use. Never without a tap. false turns them off.
enabled = "true"
days = "7"

# Private local usage recap. Opt-in; nothing is sent.
[growth]
weekly_recap = "false"

[composer]
# Double-tap Control to type a question instead of speaking it. A tap is a
# press and release of Control with no other key; two taps close together
# open a one-line box next to the companion. Enter sends it as an ordinary
# ask, Esc closes it. If the Control binds cannot be installed,
# `fallback_chord` opens it instead. false turns it off.
enabled = "true"
fallback_chord = "SUPER + SHIFT + SPACE"

[selection]
# Selected or copied text, a copied image, or a file path you pointed at
# (wisp/selection.py). The primary selection is read once at key press;
# the clipboard only when the question says "this", "that", "copied" or
# "selected". Nothing is read between presses. It reaches the answer only,
# as quoted data, never the router or the act loop.
enabled = "true"
clipboard = "true"

[images]
# Image cards (wisp/tools/imagefetch.py): an answer may show one picture.
# Only https hosts in `allow` (a comma list; each entry also matches its
# subdomains) are fetched, never more than max_kb, never longer than
# timeout_s. Empty allow keeps the built-in default (Wikimedia's image host).
allow = ""
max_kb = "4096"
timeout_s = "8"

[models]
# 3D parts cards (wisp/tools/modelfetch.py): an answer may show one small
# glTF/GLB model whose parts can be clicked to ask about. Only https hosts
# in `allow` (a comma list; each entry also matches its subdomains) are
# fetched, never more than max_kb, never longer than timeout_s. Empty allow
# keeps the built-in default (GitHub's raw host, home of the Khronos samples).
allow = ""
max_kb = "4096"
timeout_s = "8"

[verify]
# Verify ladder (wisp/verify.py, U2): each recorded action's verdict.
# The pixel rung masks a region_px square around the click point and
# diffs before/after at pixel_eps per-channel sensitivity —
# >=pixel_landed_min changed votes landed, <=pixel_missed_max votes
# missed, between them abstains to the judge. frame_wait_s bounds the
# wait for the driver's frames. The VLM judge resolves disagreements
# and bare 'effect' claims; vlm names a 'provider:model' endpoint
# (empty = primary brain), judge_timeout_s bounds it.
# vlm = ""
judge_timeout_s = "20"
pixel_landed_min = "0.02"
pixel_missed_max = "0.001"
pixel_eps = "16"
region_px = "96"
frame_wait_s = "0.5"

[act]
# which act loop runs desktop tasks: "v2" (tool calls) or "v3" (one
# command per line; waits for the screen to change after a click and
# refuses "done" when nothing changed). Left commented out, Wisp follows
# its built-in default (docs/CONFIG.md); uncomment to pin one
# engine = "@ENGINE@"
first_token_s = "8"         # v3: seconds to the model's first token
max_tokens = "400"          # v3: most tokens in one reply
settle_s = "1.5"            # v3: wait this long for a changed screen
early_done = "false"        # v3: let the decider end a task it is sure is done
replan_watch = "true"       # v3: drop queued lines when the screen changes under them (needs a decider model)

[decider]
# typed decider (step_done, needs_replan, risk): one small JSON request
# per question; a late or invalid answer takes the safe default
enabled = "true"
model = "google/gemini-2.5-flash-lite"
timeout_s = "2.5"
risk_check = "false"       # v3: ask `risk` before each action (one model call each)

[agents]
# coding-agent runtime overrides (the router key lives in [brain])
act_max_steps = 12
act_max_errors = 2          # consecutive failed tool calls tolerated
act_max_parse_misses = 1    # unparseable replies in action-text mode
act_max_seconds = 600       # wall-clock bound per run; 0 disables
act_max_usd = 0             # per-run model-spend cap; 0 disables
routine_wait_s = 120        # a scheduled routine waits this long for the network
writer_queue_max = 256      # background trajectory/recall writes queued
# OpenCode background agents (ACP). The session runs on the first of these
# the agent runtime offers; none offered = the task fails, never a default.
acp_models = "openrouter/particle-ai/particle-1,openrouter/deepseek/deepseek-v4-flash,openrouter/deepseek/deepseek-v4.1-flash,openrouter/google/gemini-3.5-flash-lite"
acp_idle_s = "900"          # a named helper's process exits after this idle
ask_timeout_s = "120"       # an unanswered agent ask is refused after this
cancel_grace_s = "10"       # cancel waits this long, then kills the process
mcp_memory = "true"         # agents may read USER.md/MEMORY.md (to OpenRouter)

[dev]
# refinement loop: a labeled-bad turn or a correction cue ("no",
# "didn't work", "instead") makes the next utterance retry with the
# failed attempt as context; pairs are measured via wispd fails.
refine = true
# the panel's Dev tab (v1 gate, recent turns with stage timings, top
# misses). Local-only; off for everyone else.
panel = false
# the run judge (wispd dev run): a cheap vision model on the dedicated
# eval key reads the screen at the end of each task. A run stops judging
# at judge_cap_usd and marks the rest unjudged.
judge_model = "google/gemini-3.5-flash-lite"
judge_cap_usd = "1.00"

[eval]
# `wispd eval` gate: the first-time-correct fraction (0-1) the owner
# requires over at least gate_min_turns labelled turns. The owner set
# the v1 bar at 60% (2026-10-27).
gate_rate = "60%"
gate_min_turns = 50
# count only turns at or after this ISO date or date-time (UTC), e.g.
# "2026-11-03", so the gate measures the build being shipped; empty
# counts every label on disk.
since = ""

[ui]
# orb/overlay theme: dark | light (wispd theme <name> swaps live)
theme = "dark"

[stt]
# Speech-to-text backend. "openai" = any OpenAI-compatible
# /audio/transcriptions endpoint (default) — Groq (base_url
# https://api.groq.com/openai/v1, model whisper-large-v3-turbo),
# OpenAI, vLLM, Together, DeepInfra. "local" = whisper.cpp (offline,
# opt-in: sh scripts/fetch_whisper.sh).
provider = "openai"
base_url = "https://api.groq.com/openai/v1"
model = "whisper-large-v3-turbo"
# env var / .env key holding the API key — comma list tries sources in
# order, e.g. "omaseal://groq/default,GROQ_API_KEY" (keyring first,
# plain env/.env fallback so non-omaseal installs still work)
key_env = "GROQ_API_KEY"
# language you speak. "auto" lets the hosted model detect it and Wisp
# answers and speaks in that language; or pin one: es, de, fr, ja,
# pt-BR. The local small.en model is English only.
language = "auto"

# vocabulary priming — project names, jargon; whisper.cpp --prompt /
# `prompt` param on the openai provider (huge accuracy win on names)
prompt = "Wisp, wispd, Omarchy, Hyprland, OpenRouter"

[web]
# Web app a role opens when its default handler is a browser (a native
# client such as thunderbird is launched as usual). No '#' in a URL: the
# config parser reads it as a comment.
mail = "https://mail.google.com"
calendar = "https://calendar.google.com"
# Live lookups for the answer route: "auto" searches the web for questions
# about weather, news, scores, prices and the like when the answer model is
# on OpenRouter; "true" forces it on; "false" never searches.
search = "auto"
search_max_results = "3"

[memory]
# Opt-in constitution file. Empty means sync does not read or write
# a managed block in MEMORY.md.
constitution = ""

[skills]
# Opt-in directory of */SKILL.md trees. Empty means sync imports nothing.
import_dir = ""

[dictation]
# what `dictate` does with the transcript: raw (verbatim), cleanup
# (grammar/spelling pass, words preserved), compose (ramble -> finished
# text in the focused app's genre). "dictate raw ..." overrides per
# call; "write an email ..." phrasing triggers compose.
mode = "cleanup"
# extra window classes that count as terminals for the newline guard
# (comma list; built-ins: foot, alacritty, kitty, ghostty, wezterm)
# terminal_classes = "cool-retro-term"
# model override for the cleanup/compose pass, "provider:model" like
# [brain] default — falls back to the brain chain when unset
# model = ""
# every finished dictation is kept locally (never sent anywhere, never in
# a prompt) so a failed insert loses nothing: `wispd dictate history|retry|
# copy|clear`. Bounded by count and age; "false" keeps nothing.
history = "true"
history_max = "100"
history_days = "7"
# per-app profiles (VoiceInk-style Power Mode, thin): one section per
# class pattern, matched *pattern* against the focused window class
# [dictation.profiles.chromium]
# mode = "compose"
# style = "professional email"
# auto_send = false          # true asks before pressing Return

[recall]
# semantic recall via embeddings: "none" = FTS5 only (zero keys needed).
# provider = "openai" uses any OpenAI-compatible /embeddings endpoint —
# OpenRouter default below; model dims are auto-detected on first write.
provider = "none"
base_url = "https://openrouter.ai/api/v1"
model = "openai/text-embedding-3-small"
key_env = "OPENROUTER_API_KEY"

[budget]
# Paid-model spend caps in USD (usage ledger, wisp/ledger.py). At a cap,
# paid FALLBACK entries are refused; the primary brain still runs unless
# gate_primary = "true". Local models always keep working. Blank = no
# cap. Day and month roll over by local date.
# daily_usd unset = the legacy [brain] daily_cap_usd, else 8.00.
# daily_usd = "8.00"
monthly_usd = "160.00"
gate_primary = "false"

[brain]
# router: "act" (local fast paths, then the conversational act loop),
# "chat" (answer without execution), or "off" (clarify via choices).
# Saved legacy "jev" values fall back to act; no decision service is called.
router = "act"
# answer provider as "name:model" — named sections below or any
# [brain.<name>] table you add (kind: openai_compat | ollama)
default = "openrouter:google/gemini-3.5-flash-lite"
# fallback chain tried after `default`, comma-separated name:model.
# Paid entries (openrouter, or paid = "true" on the section) are skipped
# unless allow_paid = "true". Example: "mlx:ornith, ollama:ornith"
fallback = ""
allow_paid = "false"
# an entry must stream its first token within this many seconds or the
# chain moves on (a cold 21 GB model must not leave the turn stuck)
first_token_s = "3"
# background agent runtime: "auto" (probe PATH, opencode first) or an
# explicit opencode | codex | claude | devin
agent_runtime = "auto"

# Built-in provider sections — override or add [brain.<name>] tables.
[brain.openrouter]
kind = "openai_compat"
base_url = "https://openrouter.ai/api/v1"
# "global" (default) or "us": us sends every OpenRouter call to
# https://us.openrouter.ai/api/v1. It serves fewer models (no google/gemini-*
# for one); `wispd doctor` lists configured models the region cannot serve.
region = "global"
key_env = "keyring://wisp/openrouter,OPENROUTER_API_KEY"
vision = "true"
tools = "true"

[brain.ollama]
kind = "ollama"          # native /api/chat
base_url = "http://localhost:11434"
vision = "false"
tools = "false"

# An Ollama entry that takes screenshots, for [ground] vlm_brain.
[brain.ollama_vision]
kind = "ollama"
base_url = "http://localhost:11434"
vision = "true"
tools = "false"

[brain.lmstudio]
kind = "openai_compat"
base_url = "http://localhost:1234/v1"
vision = "false"
tools = "false"

[brain.mlx]
kind = "openai_compat"   # mlx-lm server, probed on /v1/models
base_url = "http://localhost:8080/v1"
vision = "false"
tools = "false"

[local]
# Local model servers (llama.cpp / ollama / UI-TARS) are opt-in. Off:
# onboarding skips the local ladder, grounding drops the uitars
# provider, and `wispd install --units` skips the llama/jev-shim units.
# Brains still come from [brain]; OpenRouter is the default.
enabled = "false"

[trial]
# B34, off and not live: a capped first-run brain through a proxy the owner
# runs (scripts/trial_proxy). Needs enabled = "true" and an https url. Text
# only: no screenshot is ever sent. Cost cap and terms: docs/COSTS.md.
enabled = "false"
url = ""

[clibrain]
# B34, off: let `[brain] default = "cli:claude"` (or cli:codex) answer
# through your own coding-agent CLI. Sign-in stays in that CLI; Wisp never
# reads its credentials. Terms: docs/COSTS.md.
enabled = "false"

[handsfree]
# Opt-in (B33): double-tap the talk key to keep listening after release; the
# next tap sends. Off means hold-to-talk is exactly as it always was.
enabled = "false"

[wakeword]
# Opt-in (B33): listen for the phrase with the local whisper.cpp model, with
# nothing sent anywhere until it is heard. Refuses to turn on over open
# speakers. See docs/PRIVACY.md.
enabled = "false"
phrase = "hey wisp"

[health]
# probes of LOCAL endpoints (Jev, brain chain, optional extras); remote
# endpoints are never probed. Results ride state.json `health`.
enabled = "true"
interval_s = "30"      # idle probe period
press_stale_s = "10"   # on hotkey press, re-probe anything older
timeout_ms = "500"
# optional extra endpoints to watch:
# ollama = "http://127.0.0.1:11434"
# uitars = "http://127.0.0.1:8081"
# `wispd models start [--run]`: user units behind each endpoint name
# [health.units]
# jev = "llama-jev,jev-shim"
# brain_mlx = "llama-local"
# uitars = "llama-uitars"

# Local GPU models via llama.cpp Vulkan servers (uncomment to use).
# `wispd` reads these like any other brain provider.
# [brain.llama_local]
# kind = "openai_compat"   # Ornith-35B + mmproj on llama-server :8080
# base_url = "http://127.0.0.1:8080/v1"
# vision = "true"
# tools = "true"
# [brain.uitars]
# kind = "openai_compat"   # UI-TARS-7B on llama-server :8081 — emits
# base_url = "http://127.0.0.1:8081/v1"   # 'Action: click(x,y)' text
# vision = "true"                          # instead of tool_calls
# tools = "false"
# action_text = "true"
[debug]
# full-fidelity event stream to ~/.local/share/wisp/trace.jsonl —
# every stage of every turn (record/stt/decision/tools/brain/tts/ipc)
# with ms timings, for local replay debugging. Never logs keys.
trace = true

[voice]
# spoken replies: "auto" (default) speaks when a Groq key resolves (and a
# player exists), else stays off; "true" always (espeak or cmd without a
# key), "false" never. With no usable voice it is a silent no-op
enabled = "auto"
# "groq" speaks with Groq Orpheus (English; needs the same Groq key as
# speech-to-text and the model terms accepted once in the Groq console);
# espeak or [voice] cmd speaks when Groq cannot. "espeak" never asks Groq
provider = "groq"
tts_model = "canopylabs/orpheus-v1-english"
# autumn, diana, hannah, austin, daniel or troy
tts_voice = "hannah"
# custom TTS command (e.g. piper); the message is written to its stdin,
# never put on the command line (other local accounts can read argv). A
# `{text}` token is dropped. Empty = espeak default.
cmd = ""
# per-language voices, "es=es-mx,de=de". Empty = the built-in espeak voice
# named for the language when it has one, else the default voice (said
# once). A custom cmd can use {lang} or {voice}.
lang_voices = ""
# show the answer text in the bubble while it is spoken; false = the voice
# is the answer (a muted speaker still shows it)
captions = true
# opt-in: while the key is held, open a secure connection to the answer
# model's host (no request is sent; local models are skipped) so the first
# call skips the handshake. Needs warm on (the default)
preconnect = false

[quiet]
# hold announcements nobody asked for while a call or screen share is on
on_calls = true

[teach]
# "show me how to X", "teach me X" and "I want to learn X" start a
# walkthrough; false sends those phrasings down the normal route.
# [brain] router = "off" overrides it (those turns clarify instead).
auto = true
# most planner calls one walkthrough may make (the first plan and every
# re-plan from a fresh screenshot); at zero Wisp wraps up out loud
turn_budget = 6

[notify]
# desktop toasts (D-Bus org.freedesktop.Notifications; notify-send fallback)
enabled = true
# silent window, may cross midnight; empty = never quiet
quiet = ""
# identical toasts inside this many seconds are dropped
dedupe_secs = 60
# toast expiry; buttons (Retry, Open log) only when the server supports them
timeout_ms = 5000
actions = true

[report]
# opt-in error reporting to GlitchTip (Sentry-compatible). Off while dsn
# is empty. dsn may be omaseal://svc/acct. Only typed error codes and a
# scrubbed context are sent: never transcripts, screenshots, typed text,
# paths with your username, env values or keys.
dsn = ""
per_code_per_hour = 3
global_per_hour = 20
dedupe_secs = 300
queue_max = 50

""".replace("@ENGINE@", DEFAULT_ENGINE)


_DEFAULT_APPS = {
    "linux": {
        "browser": "chromium", "terminal": "ghostty", "files": "nautilus",
        "vscode": "code", "music": "spotify",
        "settings": "gnome-control-center", "browser_new_tab": "chromium",
    },
}


def _default_apps() -> dict:
    return dict(_DEFAULT_APPS["linux"])


def _apps_toml() -> str:
    return "[apps]\n" + "".join(
        f'{k} = "{v}"\n' for k, v in _default_apps().items())


def _default_cfg_dict() -> dict:
    return {
        "hotkey": {"mod": "SUPER", "key": "D"},
        "audio": {"seconds": "60", "whisper_model": "ggml-small.en.bin"},
        "agent": {
            "model": "typesafe/jev-1.13",
            "answer_model": "google/gemini-3.5-flash-lite",
            "session_turns": "8", "screenshots": "true",
            "risk_threshold": "9",
            "confidence_instant": "0.95", "confidence_ambiguous": "0.8",
            "autonomy": "autonomous",
        },
        "voice": {"enabled": "auto"},
        "dictation": {"mode": "cleanup", "history": "true",
                      "history_max": "100", "history_days": "7"},
        "pointer": {"backend": "auto"},
        "cua": {"timeout_ms": "800", "safety": "true", "allow": "",
                "deny": "", "max_clicks_per_min": "30",
                "max_per_turn": "12", "dry_run": "false",
                "kill_switch": "false", "confirm": "tier",
                "audit": "true", "delivery": "auto"},
        "traj": {"enabled": "true", "max_inject": "3"},
        "packs": {"keep": "200", "keep_days": "30",
                  "shots_keep": "100", "shots_keep_days": "30"},
        "docs": {"enabled": "true"},
        "chips": {"enabled": "true", "days": "7"},
        "growth": {"weekly_recap": "false"},
        "composer": {"enabled": "true",
                     "fallback_chord": "SUPER + SHIFT + SPACE"},
        "selection": {"enabled": "true", "clipboard": "true"},
        "images": {"allow": "", "max_kb": "4096", "timeout_s": "8"},
        "verify": {"judge_timeout_s": "20", "pixel_landed_min": "0.02",
                   "pixel_missed_max": "0.001", "pixel_eps": "16",
                   "region_px": "96", "frame_wait_s": "0.5"},
        "act": {"first_token_s": "8", "max_tokens": "400",
                "settle_s": "1.5", "early_done": "false",
                "replan_watch": "true"},
        "decider": {"enabled": "true", "model": "google/gemini-2.5-flash-lite",
                    "timeout_s": "2.5", "risk_check": "false"},
        "agents": {"act_max_steps": "12", "act_max_errors": "2",
                   "act_max_parse_misses": "1", "act_max_seconds": "600",
                   "act_max_usd": "0", "routine_wait_s": "120",
                   "writer_queue_max": "256",
                   "acp_models": "openrouter/particle-ai/particle-1,"
                                 "openrouter/deepseek/deepseek-v4-flash,"
                                 "openrouter/deepseek/deepseek-v4.1-flash,"
                                 "openrouter/google/gemini-3.5-flash-lite",
                   "acp_idle_s": "900", "ask_timeout_s": "120",
                   "cancel_grace_s": "10", "mcp_memory": "true"},
        "dev": {"refine": "true"},
        "eval": {"gate_min_turns": "50"},
        "ui": {"theme": "dark"},
        "brain": {
            "router": "act", "agent_runtime": "auto",
            "default": "openrouter:google/gemini-3.5-flash-lite",
            "fallback": "", "allow_paid": "false", "first_token_s": "3",
        },
        "budget": {"monthly_usd": "160.00", "gate_primary": "false"},
        "local": {"enabled": "false"},
        "health": {"enabled": "true", "interval_s": "30",
                   "press_stale_s": "10", "timeout_ms": "500"},
        "apps": _default_apps(),
    }


_SEEDED_ENGINE = [b'# click and refuses "done" when nothing changed)',
                  b'engine = "v2"']


def unseed_engine() -> None:
    marker = CFG_FILE.with_name(".engine-unseeded")
    if marker.exists() or not CFG_FILE.exists():
        return
    tmp = None
    try:
        target = CFG_FILE.resolve()
        mode = stat.S_IMODE(target.stat().st_mode)
        if not mode & 0o222:
            return
        lines = target.read_bytes().splitlines(keepends=True)
        section, seeded = None, []
        for i, raw in enumerate(lines):
            line = raw.split(b"#", 1)[0].strip()
            if line.startswith(b"["):
                section = line.strip(b"[]")
            elif section == b"act" and i and [
                    x.rstrip(b"\r\n")
                    for x in lines[i - 1:i + 1]] == _SEEDED_ENGINE:
                seeded.append(i)
        marker.touch(exist_ok=False)
    except OSError:
        return
    if not seeded:
        return
    try:
        for i in seeded:
            lines[i] = b"# " + lines[i]
        fd, tmp = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(b"".join(lines))
        os.chmod(tmp, mode)
        os.replace(tmp, target)
    except OSError:
        marker.unlink(missing_ok=True)
        if tmp:
            pathlib.Path(tmp).unlink(missing_ok=True)


RETIRED_MODELS = {
    "google/gemini-2.5-flash": "google/gemini-3.5-flash-lite",
}
_OPENROUTER_MODEL_KEYS = (("agent", "answer_model"), ("dev", "judge_model"),
                          ("brain", "fast_model"), ("brain", "teach_model"),
                          ("decider", "model"), ("grader", "model"))


def _current_model(spec: str) -> str:
    for prefix in ("openrouter:", "openrouter/"):
        if spec.startswith(prefix):
            name = spec[len(prefix):]
            return prefix + RETIRED_MODELS.get(name, name)
    return spec


def _replace_retired(cfg: dict) -> None:
    for section, values in cfg.items():
        for key, value in values.items():
            if (section, key) in _OPENROUTER_MODEL_KEYS:
                value = RETIRED_MODELS.get(value, value)
            if "openrouter" in value:
                value = ",".join(
                    part.replace(part.strip(), _current_model(part.strip()))
                    if part.strip() else part for part in value.split(","))
            values[key] = value


def load_config() -> dict:
    cfg = {}
    if CFG_FILE.exists():
        section = None
        for raw in CFG_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if line.startswith("["):
                section = line.strip("[]")
                cfg[section] = {}
            elif "=" in line and section:
                k, v = (p.strip() for p in line.split("=", 1))
                cfg[section][k] = v.strip('"')
        _replace_retired(cfg)
    else:
        CFG_DIR.mkdir(parents=True, exist_ok=True)
        CFG_FILE.write_text(DEFAULT_CONFIG + _apps_toml(), encoding="utf-8")
        cfg = _default_cfg_dict()
    return cfg


def local_enabled(cfg: dict | None) -> bool:
    v = ((cfg or {}).get("local", {}) or {}).get("enabled", "false")
    return str(v).strip().lower() == "true"


def whisper_model(cfg: dict) -> pathlib.Path:
    name = cfg.get("audio", {}).get("whisper_model", "ggml-small.en.bin")
    return WHISPER_HOME / "models" / name


STT_DEFAULTS = {
    "provider": "openai",
    "base_url": "https://api.groq.com/openai/v1",
    "model": "whisper-large-v3-turbo",
    "key_env": "GROQ_API_KEY",
}


def stt_settings(cfg: dict | None) -> dict:
    return {**STT_DEFAULTS, **((cfg or {}).get("stt") or {})}


WEB_DEFAULTS = {
    "mail": "https://mail.google.com",
    "calendar": "https://calendar.google.com",
    "stripe": "https://dashboard.stripe.com",
    "linear": "https://linear.app",
    "github": "https://github.com",
    "notion": "https://www.notion.so",
    "slack": "https://app.slack.com",
}


def web_settings(cfg: dict | None) -> dict:
    user = (cfg or {}).get("web") or {}
    return {**WEB_DEFAULTS,
            **{k: v for k, v in user.items() if str(v).strip()}}


OMASEAL_TIMEOUT_S = 3


def key_label(name: str) -> str:
    cands = [c.strip() for c in str(name).split(",") if c.strip()]
    return next((c for c in cands
                 if not c.startswith(("omaseal://", "keyring://"))),
                str(name))


def load_env_key(name: str) -> str:
    for cand in (c.strip() for c in str(name).split(",")):
        if not cand:
            continue
        if cand.startswith("keyring://"):
            ref = cand[len("keyring://"):].split("/", 1)
            if len(ref) == 2:
                try:
                    from . import platform as _platform
                    r = subprocess.run(
                        [_platform.resolve_exe("secret-tool"), "lookup",
                         "service", ref[0], "account", ref[1]],
                        capture_output=True, text=True,
                        timeout=OMASEAL_TIMEOUT_S)
                    if r.returncode == 0 and r.stdout.strip():
                        return r.stdout.strip()
                except (OSError, subprocess.SubprocessError):
                    pass
            continue
        if cand.startswith("omaseal://"):
            ref = cand[len("omaseal://"):].split("/", 1)
            if len(ref) == 2:
                try:
                    from . import platform as _platform
                    r = subprocess.run(
                        [_platform.resolve_exe("omaseal"), "get",
                         ref[0], ref[1]],
                        capture_output=True, text=True,
                        timeout=OMASEAL_TIMEOUT_S)
                    if r.returncode == 0 and r.stdout.strip():
                        return r.stdout.strip()
                except (OSError, subprocess.SubprocessError):
                    pass
            continue
        v = os.environ.get(cand, "")
        if v:
            return v
        if ENV_FILE.exists():
            for line in ENV_FILE.read_text().splitlines():
                if line.startswith(f"{cand}="):
                    return line.split("=", 1)[1].strip()
    return ""


def require_key(name: str) -> str:
    key = load_env_key(name)
    if not key:
        from . import errors_codes
        label = key_label(name)
        raise errors_codes.WispError(
            "key_missing", f"no {label} in {ENV_FILE} or environment",
            f"{label} is missing, run wispd onboard")
    return key


def load_api_key() -> str:
    return require_key("OPENROUTER_API_KEY")


def load_harness() -> dict | None:
    try:
        return json.loads(HARNESS_FILE.read_text())
    except Exception:
        return None


def set_config(section: str, key: str, value: str) -> None:
    if any(c in value for c in '"\\#\n'):
        raise ValueError("config values may not contain \" \\ # or newline")
    if (section, key) == ("wakeword", "enabled")\
            and value.strip().lower() == "true":
                                                              
        from . import wakeword
        ok, why = wakeword.can_enable()
        if not ok:
            raise ValueError("the wake word stays off: " + why)
                                                                    
                                                                 
    from . import settings_schema
    bad = settings_schema.message(f"{section}.{key}", value)
    if bad:
        raise ValueError(bad)
    if settings_schema.field(f"{section}.{key}"):
        value = value.strip()
    import re as _re
                                                                   
    for part, pat in ((section, r"[A-Za-z0-9_.-]+"),
                      (key, r"[A-Za-z0-9_-]+")):
        if not _re.fullmatch(pat, part or ""):
            raise ValueError("config section/key must match "
                             "[A-Za-z0-9_.-]+ / [A-Za-z0-9_-]+")
    CFG_DIR.mkdir(parents=True, exist_ok=True)
    if not CFG_FILE.exists():
        CFG_FILE.write_text(DEFAULT_CONFIG + _apps_toml(),
                            encoding="utf-8")
    unseed_engine()
    lines = CFG_FILE.read_text(encoding="utf-8").splitlines()
    cur_section = None
    section_start = section_end = None
    written = False
    for i, raw in enumerate(lines):
        line = raw.split("#", 1)[0].strip()
        if line.startswith("["):
            if cur_section == section:
                section_end = i
            cur_section = line.strip("[]")
            if cur_section == section:
                section_start = i
            continue
        if cur_section == section and "=" in line:
            k = line.split("=", 1)[0].strip()
            if k == key:
                lines[i] = f'{key} = "{value}"'
                written = True
    if not written:
        if section_start is None:
            lines += ["", f"[{section}]", f'{key} = "{value}"']
        else:
            at = section_end if section_end is not None else len(lines)
            lines.insert(at, f'{key} = "{value}"')
    tmp = CFG_FILE.with_suffix(".toml.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(CFG_FILE)

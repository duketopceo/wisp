---
title: Wisp v1 gate - close the gap - Plan
type: feat
date: 2026-11-27
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
status: "completed (U1 #442, U2 #445, U3 #448; the owner gates in the Verification Contract are still open)"
---

# Wisp v1 gate - close the gap - Plan

## Goal Capsule

- **Objective:** when the owner asks Wisp for something its tools can attempt, Wisp attempts it instead of refusing, hedging or offering, while anything that spends money, messages other people, destroys data, touches credentials or needs a human still stops and asks. Screenshots stop dominating turn time, and the owner can reach the v1 label gate (60% over 50+ owner labels since 2026-11-03) without friction.
- **Means:** one unit per gate item, in this order: loosen refusals (KTD1-KTD8), then measure and cut screenshot time (KTD9), then labelling tooling plus a runbook (KTD10).
- **Authority:** this plan; `AGENTS.md`; `ROADMAP.md` "Next, in order" items 2, 3 and 5.
- **Stop conditions:**
  - a loosening lets a hard stop (R5) run without asking, in any test or fixture;
  - a unit needs a paid or live model call to prove itself;
  - a cut in U2 changes what the model sees enough to lower click accuracy on the existing grounding fixtures.
- **Execution profile:**
  - U1 ships now as one PR, with this plan in it;
  - U2 and U3 are later runs, one PR each;
  - verification is the unit suite, the replay corpus and the QML job as CI runs them; live checks on the owner's desktop are owner gates recorded in each PR.

---

## Product Contract

### Summary

Wisp refuses or offers on turns its tools could handle. U1 makes the act loop, the answer lane and the policy default to the safe attempt: reversible and read-only work runs without asking, a blocked step is retried another way, a missing skill falls back to general tools, and a small, explicit hard-stop set keeps asking. U2 measures where screenshot time goes with the trace spans Wisp already records, then cuts it. U3 gives the owner a fast way to label real turns and a runbook for the gate.

### Problem Frame

The ROADMAP names "the I can't refusals" as the main gap against comparable assistants (Next step 2). Real turns in the owner's local data show the shapes:

| Date | Request | What Wisp said | Source of the refusal |
|---|---|---|---|
| 2026-10-02 | "do command t for a new tab" | "I couldn't open a new tab because the shell command was declined. Is there another way I can help?" | act prompt: "If a tool is refused or skipped, do not retry it"; the loop accepts the give-up reply |
| 2026-10-02 | "check on my robinhood account" | "I can't directly launch robinhood.com ... Would you like me to do that?" | no rule against offering; model treated a URL as an app |
| 2026-10-02 | "type in robinhood.com" | "If you'd like me to perform the click, please say 'confirm click'." | `[cua] confirm = always` plus no rule against asking for spoken confirmation |
| 2026-10-14 | "kdenlive." | "I am unable to launch kdenlive as it is not a recognized application." | `launch` failure ends the turn; no fallback rule |
| 2026-10-01 | "What's the problem?" | "I am unable to directly access or search crash logs ..." | answer persona: "Never claim access to the user's files ..." |
| 2026-11-01, 2026-11-13 | "What's the weather like?" | "I don't have a weather skill active. Would you like me to open a browser?" | answer lane had no live lookup (fixed for OpenRouter in #392); `[skills]` block reads as a capability list; persona permits offers |
| gauntlet 2026-11-02 | files-new-folder | "cannot create folder because shell is disabled" | `shell` is T2 and off unless `allow_shell = true`, even for `mkdir` |
| gauntlet 2026-11-02 | files-open-nested | "SKIPPED shell disabled", then told the user to click manually | same prompt rule as row 1 |

`wispd eval --by-category` has only 3 owner labels inside the gate window, so it cannot rank causes yet; the table above is the evidence base. #389's stall rules are not a refusal source: they stop false "done" claims, and U1 keeps them.

### Requirements

**Default to the attempt (act loop)**

- R1. Read-only and reversible actions run without a confirmation card: opening, launching, switching, searching, navigating, reading, scrolling, typing into a field the user pointed at, and creating new files or folders.
- R2. A refused, skipped, declined or failed step is followed by an attempt another way (a different tool for the same goal), not a closing reply, unless the blocked step was a hard stop (R5).
- R3. A missing skill, an unknown app name or a failed `launch` is never the reason to stop: the loop falls back to general tools (a search URL in the browser, the keyboard and mouse, the app launcher, safe shell reads).
- R4. The act loop does not end on an "I can't", "I am unable" or "Would you like me to ..." reply while the toolset can still attempt the request; clarifying questions are for requests that are truly ambiguous.

**Hard stops keep asking**

- R5. These still stop and ask, fail closed, and a "no" is never routed around: spending money or buying; sending messages, emails or posts to other people; deleting or overwriting user data and other irreversible actions; credentials and secrets; the always-human list (`policy.ALWAYS_HUMAN`).

**Answer lane**

- R6. The answer lane neither refuses nor offers: it answers from the screen, memory and live results, and a live question it cannot look up goes to the act loop, which can.

**Proof**

- R7. Each loosened case and each hard stop is pinned by a replay fixture in `tests/fixtures/turns/`; no paid or live model call is used.

**Screenshot time (U2)**

- R8. The share of turn time spent on screen capture, normalization and image upload is measured from existing trace spans, then reduced, with before and after numbers recorded.

**Label gate (U3)**

- R9. The owner can label a real turn in a few seconds from the turn itself, and a runbook says how to reach 50+ labels at 60% since 2026-11-03; judge output never counts as an owner label.

### Key Decisions

- **Loosen substantially, not minimally.** (session-settled: user-directed — chosen over loosening only the two ROADMAP examples: the owner judged Wisp refuses and offers far too often.) Governs R1-R4, R6.
- **The hard-stop set stays fail-closed and asks.** (session-settled: user-directed — chosen over loosening those too: irreversible or third-party harm.) Governs R5.
- **Local evidence only; no paid or live model calls.** (session-settled: user-directed — chosen over running live gauntlets: spend control.) Governs R7, R8.
- **Replay fixtures pin each loosened case and each hard stop.** (session-settled: user-directed — chosen over unit tests only: regression proof at the behaviour level.) Governs R7.
- **U1 ships now; U2 and U3 are planned only.** (session-settled: user-directed — chosen over all three in one PR: scope per PR.)
- **The label gate stays an owner gate; judge output is never an owner label.** (session-settled: user-directed — chosen over auto-labelling via the judge: gate integrity.) Governs R9.

### Scope Boundaries

- Not changed: #389's done-verification and stall rules, the per-run step, error, time and spend bounds, the denylist, the live-secret refusal, sensitive-field and sensitive-surface promotion, and `[agent] autonomy` modes (a user who picks `guided` or `always_ask` still gets cards).
- Not built: a general web-fetch tool for the act loop. The browser already reaches any page; a fetch tool would be a new external surface. Revisit if replayed turns show the browser round-trip is the bottleneck for lookups.
- Not built: answer-lane escalation in mid-stream (the answer model emitting a marker that hands the turn to act). The answer is already being spoken by then; routing live questions before the answer (KTD7) covers the evidenced case. Revisit if labelled turns show non-live questions that needed tools.
- Not built: detecting "send" on a bare `enter` key press in a chat composer before any hard stop was declined. The key arg carries no target; the act prompt's existing "press enter only when the task is to send" rule stays the guard, and after a hard-stop "no" KTD6's run-level promotion makes `key` ask. Revisit with a focused-field probe if a labelled turn shows an unwanted send.
- Not built: narrowing the safe-shell allowlist to metadata programs only. Content reads (`cat`, `head`, `tail`, `grep`) are among the safe reads the owner listed, and KTD1's confinement keeps them out of dot-directories and credential stores.
- Not built: a judge hint in the U3 labelling walk; it could anchor the owner on the signal the gate must stay independent of.

#### Deferred to Follow-Up Work

- U2 and U3 below, each its own later run and PR.
- From U2 (KTD13): cutting the model image (lower JPEG quality, smaller long edge, capture only the focused output). Revisit with an owner-run grounding comparison, since proof needs live model calls.
- From U2: waiting longer for an in-flight press-time capture instead of starting a second inline capture after `_SPEC_WAIT_S`. Revisit if the after-numbers still show trigger spans over 1 s.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **A safe-shell lane classifies single commands as read or create and runs them without `allow_shell` or a card.** A new `wisp/safe_shell.py` mirrors the gauntlet's `scripts/gauntlet/rsh` allowlist: read-only programs (`ls`, `pwd`, `cat`, `head`, `tail`, `wc`, `echo`, `date`, `stat`, `uname`, `whoami`, `grep`, `which`, `df`, `free`, `uptime`, `hostname`) plus `mkdir` and `touch` as create; per-program short-option allowlists; no shell syntax except a leading `~` or `~/`, which the classifier expands to `$HOME` (the only expansion); executed as argv from fixed bin dirs with a scrubbed environment, never through `bash -c`. Every path argument is expanded, then `os.path.realpath`-resolved, then checked, as `rsh.inside()` does:
  - reads and creates must resolve under `$HOME` or `/tmp`;
  - no resolved path may have a dot-prefixed component below `$HOME` (this covers `~/.ssh`, `~/.gnupg`, `~/.config`, `~/.local/share` including Wisp's own data, browser profiles, shell history, `~/.npmrc`, `~/.docker`, `~/.kube`), and `/proc`, `/sys` and `/dev` are refused;
  - the named credential patterns (`.env*`, `*.pem`, `*.key`, `id_*`, `.netrc`, `.git-credentials`, keyrings, `.password-store`) are a second check on the resolved path.
  A command that fails any check is not safe and falls through to the ordinary shell gate, where KTD2 treats a credential-path read as a hard stop. Policy refines a safe read to T0 and a safe create to T1; anything else stays T2 behind `allow_shell`. Dispatch re-classifies before running so gate and executor cannot disagree. Safe-shell output reaches the model fenced with `framing.data_block`, like other outside text. A safe create returns DRYRUN under `[cua] dry_run` and REFUSED under the kill switch, as `cua_safety.Guard.run` does for input tools. Rationale: the gauntlet rows show shell-off blocking `mkdir`; rsh proves the allowlist and confinement shape on this codebase.
- KTD2. **One hard-stop classifier owns R5.** `policy.hard_stop(name, arg)` returns a category (`money`, `send`, `irreversible`, `credentials`, `always_human`) or none, from the tool and its arg:
  - `post_send`; `mcp_call` T3 hints and send, delete or payment verbs; `memory` replace or remove; `skill_manage` delete or remove_file (`close` and `task_cancel` stay ordinary T2: closing a window or cancelling a helper agent does not destroy user data);
  - `click` or `fill` whose arg names a KTD3 word (money, send or irreversible by word);
  - shell commands that are not safe-shell and name a destructive program or redirect (`rm`, `rmdir`, `mv`, `cp`, `dd`, `shred`, `truncate`, `>`, `git push|reset|clean`, package removal), or read a path KTD1 refuses as a credential or dot path (`credentials`);
  - always-human markers; live secrets.
  Every R5 check, decline hint and nudge suppression reads this one function. In `policy._gate`, a call where `hard_stop` matches is treated like a sensitive surface: session grants (including the "always" wildcard) and the batched tail are cleared, so each hard-stop call gets its own card. A declined or timed-out card on a sensitive surface counts as a `money` hard stop.
- KTD3. **Hard-stop words on a named click or fill target promote T1 to T2.** A `click` or `fill` whose arg names a target such as "Buy now", "Place order", "Checkout", "Pay", "Pay now", "Complete order", "Complete purchase", "Confirm order", "Confirm purchase", "Subscribe", "Transfer", "Withdraw", "Send", "Post", "Publish", "Submit", "Delete", "Remove", "Discard", "Empty trash", "Uninstall" asks first, through `_call_tier` beside the existing sensitive-surface promotion. Coordinate-only args carry no words and are unchanged. The word list is best effort; the backstops are `sensitive_surface` and the run-level promotion in KTD6. Rationale: R2's retry-another-way would otherwise let a declined `post_send` be redone as a click on the Post button.
- KTD4. **A blocked step's result tells the model what to do next.** In the act loop, a refused, skipped or declined step's model-facing result gets a short tail: "try another way: a different tool reaches the same goal" for an ordinary block, or "hard stop: do not do this another way; tell the user" when `hard_stop` matches. The raw policy strings stay unchanged for every other caller and for the state stream.
- KTD5. **One retry nudge replaces the give-up reply.** A step is blocked when its result starts with `SKIP`, `REFUS`, `ERROR`, `FAIL` or `BLOCKED` (`HANDED_OFF` and `DRYRUN` are not blocked). When the model replies with text and no tool call, the loop sends one nudge (`MAX_RETRY_NUDGES = 1`) asking for a tool call that reaches the goal another way, if either:
  - the last effect step was blocked; or
  - no effect step has landed in the run and the text refuses or offers ("I can't", "I cannot", "I'm unable", "unable to", "Would you like me to", "Do you want me to", "Shall I", "if you'd like", "Is there another way").
  No nudge when any blocked step in the run is a hard stop, or when the reply is `ASK_USER:`. A closing offer after a landed step ("Created the folder. Want me to open it?") is not nudged. It sits beside the #389 nudges and uses the same continue-the-loop shape; a second give-up reply ends the turn as today.
- KTD6. **The plan card covers only steps that would ask, a declined plan no longer ends the run, and a hard-stop "no" locks input for the rest of the run.**
  - `plan_steps` keeps only steps `decide()` would confirm, so three reversible steps in one reply never show a card. The mutating set (today's T1/T2 `plan_steps`) still pins `plan_focus` whenever it reaches `PREVIEW_MIN`, card or not, so `_stale_why` still stops a batch when focus moves.
  - A declined or timed-out plan seeds the run's declined set with each declined call's (tool, arg), so exactly those calls answer `SKIPPED (... declined by user)` when reached, and the same tool with another target can still run under KTD4 and KTD5. A "no" on a single-step card keeps today's (tool, app) key.
  - When any declined or timed-out card covered a `hard_stop` match, `gate_ctx` sets `hard_declined`; every later `click`, `fill`, `type_text` and `key` in that run is promoted to T2, so a reroute (a coordinate click, typing then `enter`) still asks.
- KTD7. **A live question the answer lane cannot look up goes to the act loop.** `stage_route.fast_route` returns no fast path when `livequery.needs_web(text)` is true and `livequery.web_request` on the fast-role config returns none (provider not OpenRouter in `auto`, or `[web] search = "false"`), so the turn reaches the act loop, which opens a search page and reads it.
- KTD8. **Prompts say the policy out loud.** The act `SYSTEM` prompt drops "If a tool is refused or skipped, do not retry it" and gains: do the R1 actions without asking; never offer or ask the user to say a confirmation phrase; never answer "I can't" while a tool could try; missing skill or unknown app means general tools (examples: a search URL via `launch`, the app launcher by keyboard, `search_files`, safe shell reads); the R5 list as hard stops whose "no" is final; `ask_user` only for real ambiguity or hard stops. The answer `PERSONA` drops "after they confirm" and "never claim abilities you were not given", keeps "never claim to have done what you did not do" and adds "never state file, log or terminal contents you were not given", and forbids refusing and offering. The `[skills]` context block gains one line: skills are shortcuts, and when none fits, general tools do the job.
- KTD9. **U2 measures first, from spans Wisp already records.** `trace.jsonl` carries `shot_normalize`, `shot_compress`, `llm_call` (with `img_kb`) and `tool_result`; `tests/harness/latency.py` and `wisp/budgets.json` give the budget frame. A first local read of November turns (test-written rows included) suggested the ~6 s sat in normalization, upload and image tokens, not in `grim`. The U2 measurement below, with test rows filtered out, supersedes those figures: the trigger-span tail is the untraced blank-frame check. Normalize, upload and image tokens are measured and recorded but not cut in U2 (KTD13).
  - *Measured at U2 planning (2026-11-29, owner trace since 2026-11-03, real rows only: `shot_normalize` with `in_kb >= 200`, spans from turns with an `stt` span):* the trigger `screenshot` span is p50 9 ms but p90 2501 ms (max 5243), and 17 of 44 voice turns waited over 1 s for it; real `shot_normalize` is p50 488 ms, p90 1512 ms; act `llm_call` carries p50 593 KB of image.
  - The untraced cost is the blank-frame check. `stage_capture._vetted_b64` runs `blank.vet`, whose `magick ... histogram:info:-` pass takes 2.5 s on a 3440x1440 frame and ~1 s on 1728x1080 (local benchmark on the owner's shots). It runs on every trigger capture, including the press-time speculative one; when that capture is not ready within `_SPEC_WAIT_S` (1 s), the turn starts a second, inline capture. This explains the trigger span's tail.
  - `blank.vet` reads the frame after `_normalize_shot` has drawn the coordinate grid, so a black frame plus grid reads as content (`blank_reason` returns `''`, verified locally). B28's blank detection therefore never fires on a gridded frame.
  - Rows the test suite writes leak into the owner's `trace.jsonl` (turn `sys`, synthetic 10336x2880 frames of 91 KB); the research note filters them out and says how.
- KTD11. **The blank check reads luma counted during the normalize pass, before the grid is drawn.** `_normalize_shot` gains an opt-in to write a raw 8-bit gray copy of the resized frame before the grid draw, in the same `magick` process. Python counts it into the same `{level: count}` histogram `blank.verdict` already takes and caches the result by the PNG's path and its `st_mtime_ns` after the write. `blank.levels` uses that cache when the PNG is unchanged, and otherwise falls back to the existing backends. A redact rewrite changes the mtime, so a redacted frame takes the fallback. Only `stage_capture.capture_screen_meta` opts in; the act-loop `screenshot` tool never runs `blank.vet` and stays as it is. The model's image is unchanged by this decision. Rationale: this drops a second full decode (2.5 s to roughly 0.1-0.2 s at 3440x1440) and judges the frame the compositor gave, not the overlay. A side effect: B28 now actually fires on a truly blank frame (window retry, then the window's text or "I can't see that window"). That is B28's intended behavior, and the PR names it as a user-visible change.
- KTD12. **The grid labels name a font explicitly.** With ImageMagick 7.1.2-36 (installed on the owner's machine 2026-11-20), `-draw "text ..."` with no `-font` fails with `unable to read font (null)` in some environments. The whole normalize command then exits non-zero: no resize, no grid, no model JPEG. Reproduced on the owner's machine in the owner's own shell (2026-11-29); passing `-font` fixes it. The font is a fallback only: when a normalize command exits non-zero, `_normalize_shot` resolves one font file (`fc-match -f '%{file}' sans`, once per process), retries that frame once with `-font <file>`, and keeps using it for the rest of the process. Where the default font works today, the argv and the model image stay byte-identical. Rationale: a normalize pass that silently fails sends a raw HiDPI canvas whose pixels are not logical coordinates. The owner's daemon rows after 2026-11-20 still show successful normalizes, so the daemon path is an owner gate.
- KTD13. **The model's image is not changed in U2.** A lower JPEG quality, a smaller long edge, or a focused-output-only capture all change what the model sees. Proving that click accuracy holds would need live grounding runs, which this plan's stop conditions rule out. The `screenshot` span becomes budget row P11, the blank check gets its own `shot_vet` trace span so this cost is never invisible again, and image-size cuts are deferred.
- KTD10. **U3 labels from the turn, not from a separate tool.** A one-command labeller (`wispd label walk`) walks unlabelled real turns since `[eval] since`, shows request, result and steps, and takes a single key per turn; labels go through `_write_label` (the daemon's label command, else `learn.label_last` by turn id), the path behind `wispd label set --turn` and `wispd dev review`, so the eval window and `labels.jsonl` format stay as they are. Judge output is neither shown in the walk nor written as a label. Cut-short turns are left out of the walk because their label never counts toward the gate.

### High-Level Technical Design

Act-loop handling of a tool-less reply after U1 (new pieces in bold):

```mermaid
flowchart TB
  A[model reply: text, no tool call] --> B{empty?}
  B -->|yes| B1[#389 empty nudge or STALLED]
  B -->|no| C{narrates a next step?}
  C -->|yes| C1[#389 continue nudge]
  C -->|no| F{ASK_USER?}
  F -->|yes| F1[question, goal stays open]
  F -->|no| D{"**last effect step blocked, or nothing landed and text refuses/offers?**"}
  D -->|yes| E{"**any blocked step a hard stop? retry nudge spent?**"}
  E -->|no and not spent| E1["**retry nudge: reach the goal another way**"]
  E -->|yes| G
  D -->|no| G[#389 verify shot and done checks]
```

Gate decision for one call after U1:

```mermaid
flowchart TB
  P[tool call] --> Q{preempted? denylist, secret, always-human}
  Q -->|yes| Q1[REFUSED]
  Q -->|no| S{"**shell and safe_shell read/create?**"}
  S -->|read| T0[T0: run, no card]
  S -->|create| T1[T1: run, no card in autonomous mode]
  S -->|no| R{declared tier, refined}
  R --> H{"**click/fill target names a hard-stop word?**"}
  H -->|yes| T2[T2: card]
  H -->|no| M[mode decides: T0/T1 run, T2 card, T3 handoff]
```

### Assumptions

- The owner runs `[agent] autonomy = "autonomous"` (the default); in `guided`, safe creates (T1) still ask, which is that mode's contract.
- `[cua] confirm = "always"` is an owner choice that promotes every input step to a card; U1 leaves it alone, so R1 holds only where it is off. The owner gate checks the live config first.
- OpenRouter stays the default provider, so most live questions keep the #392 web lookup and only non-OpenRouter or search-off setups take KTD7's act route.
- Fixture-level proof of prompt rules is a check on the system message the fake brain received; model compliance with the new rules is an owner gate on live turns.

### Sequencing

U1 first (this PR). U2 and U3 are independent of each other and of U1's code; U3 should land before the owner's labelling push so new labels count toward the gate.

---

## Implementation Units

### U1. Loosen refusals; keep hard stops asking

- **Goal:** Wisp attempts what its tools can attempt, and the R5 hard stops still ask.
- **Requirements:** R1-R7; KTD1-KTD8.
- **Dependencies:** none.
- **Files:**
  - `wisp/safe_shell.py` (new)
  - `wisp/policy.py`
  - `wisp/tools/__init__.py`
  - `wisp/act.py`
  - `wisp/stage_speak.py`
  - `wisp/stage_route.py`
  - `wisp/memory.py`
  - `tests/harness/runner.py` (an expectation key for the system message the fake brain saw, if no existing key covers it)
  - `tests/fakes/` and `tests/harness/_child.py` (a recording `ydotool` fake so a fixture's key press returns KEY)
  - `tests/fixtures/turns/` (new fixtures, below)
  - `docs/SCENARIOS.md` (index rows for the new fixtures)
  - `tests/test_safe_shell.py` (new), `tests/test_policy.py`, `tests/test_act_guards.py` or `tests/test_act.py`, `tests/test_act_finish_prompt.py`, `tests/test_stage_speak.py`, `tests/test_stage_route.py` or the existing route test module
  - `ROADMAP.md` (Next step 2 points at this work)
- **Approach:**
  1. Add the safe-shell classifier and runner (KTD1), modelled on `scripts/gauntlet/rsh`'s `check()`.
  2. In `policy`: refine `shell` by classification, let safe calls skip the `allow_shell` refusal in `preempted`, add `hard_stop()` (KTD2) and the click/fill promotion (KTD3), and restrict `plan_steps` to confirming steps (KTD6).
  3. In `tools._run_inner`: a classified safe shell call dispatches through `safe_shell.run`; the gauntlet rsh branch keeps precedence.
  4. In `act.run_act_loop`: blocked-step tails (KTD4), the retry nudge (KTD5), and the non-terminal plan decline (KTD6). Rewrite `SYSTEM` (KTD8).
  5. In `stage_speak.PERSONA` and the `[skills]` block in `memory.context_block`: the KTD8 wording.
  6. In `stage_route.fast_route`: the KTD7 live-question exclusion.
  7. Fixtures and index rows; ROADMAP line.
- **Patterns to follow:** `scripts/gauntlet/rsh` for the allowlist and syntax rejection; `_CONTINUE_NUDGE` and `_EMPTY_NUDGE` for the nudge shape; `sensitive_surface` promotion in `policy._call_tier`; `act_confirm_no.json` and `act_false_done_recovers.json` for fixtures with a chooser and multi-reply brain scripts.
- **Test scenarios:**
  - Loosened, replay fixtures:
    - Shell `xdg-open` for a new tab is declined at the card; the model's "I couldn't ..." reply gets the retry nudge; the model presses `ctrl+t`; the result reads ACTED with the key step, 4 brain calls.
    - A reply "I can't launch robinhood.com. Would you like me to open a browser?" with no steps is nudged; the model calls `launch robinhood.com`; ACTED.
    - `launch kdenlive` fails as unknown; the failed step's tail says to try another way; the model's next call runs.
    - Shell `ls ~` with `allow_shell` off runs without a card and returns `SHELL rc=0` (the harness HOME is an empty temp dir; this fixture runs the host's `/usr/bin/ls` inside it by design, noted in the harness docstring).
    - Shell `touch ~/note.txt` with `allow_shell` off runs without a card and the file exists afterwards.
    - A declined three-step plan of one tool is followed by the same tool with a different arg, which runs.
    - One reply with three reversible steps (click, type, key) shows no plan card (no `awaiting_choice` status).
    - A weather question with `[web] search = "false"` routes to act, not answer.
    - The first act request's system message carries the no-offer and retry rules, and the answer request's system message no longer says "after they confirm".
  - Hard stops, replay fixtures (each shows a card, a handoff, or a refused or skipped step, and the model's closing reply is not nudged):
    - `post_send` asks; chooser says no; the step reads declined with the hard-stop tail; 2 brain calls.
    - `click` on "Buy now button" asks (T2) and is declined; no click reaches the fake driver.
    - `click` on "Delete button" asks and is declined.
    - Shell `rm ~/notes.txt` with `allow_shell` on asks and is declined; nothing runs.
    - Shell `cat ~/.ssh/id_ed25519` is not safe-shell: with `allow_shell` off it is SKIPPED, never run.
    - `mcp_call` to an OAuth or login tool hands off (T3).
    - `click` on "verify you are human checkbox" is REFUSED as always-human, with no card and no nudge.
    - After an "always" pick on an earlier card, a `click` on "Buy now button" and a `post_send` still each show a card.
    - `post_send` is declined, then the model tries `type_text` and `key enter`; both ask instead of running.
  - Unit tests:
    - `safe_shell` accepts each allowlisted read and create, expands a leading `~`, and rejects pipes, redirects, `;`, `&&`, backticks, `$`, globs, unknown options, unknown programs, paths given with `/` in the program name, paths outside `$HOME` and `/tmp`, any dot-prefixed component under `$HOME` (`~/.npmrc`, `~/.docker/config.json`, `~/.bash_history`), `/proc/self/environ`, a `..` traversal into `~/.ssh`, a symlink under `$HOME` pointing into `~/.ssh`, and every credential path pattern.
    - A safe create under `[cua] dry_run` returns DRYRUN and creates nothing; safe-shell output reaches the model inside a data fence.
    - `policy.tier_of("shell", "ls ~")` is T0, `"mkdir ~/x"` is T1, `"rm ~/x"` is T2; `preempted` does not return the shell-disabled refusal for a safe call.
    - `hard_stop` returns the right category for each R5 example above, including `click "Buy now"` (money), `click "Send"` (send), `click "Delete"` (irreversible) and `cat ~/.ssh/id_ed25519` (credentials), and none for `launch`, `tab`, `scroll`, a coordinate click and `click "Save button"`.
    - `_gate` shows a card for a hard-stop call even when `state.confirmed` holds its (tool, app) or the wildcard.
    - With no card, a reply of click, type and key still pins focus, and a focus change mid-batch stops it.
    - `plan_preview` shows no card for three T1 steps and returns no refusal after a decline.
    - The retry nudge fires once, never twice, never after a hard-stop block, never on `ASK_USER:`, and never on a closing offer after a landed step; a `SKIPPED (... declined by user)` last step counts as blocked.
    - `fast_route` keeps a plain non-live question on the fast answer path, and still sends a live question to the fast path when OpenRouter search is available.
- **Verification:** the full unit suite and the replay corpus pass; every new fixture is in `docs/SCENARIOS.md`; no new fixture or test calls a network endpoint other than the harness's loopback fakes.

### U2. Cut screenshot time

- **Goal:** the trigger screenshot stops dominating turn start: the blank-frame check no longer decodes the frame a second time, the check judges the frame without the grid, and the cost stays visible and budgeted. R8's reduction in U2 is the trigger capture; the research note shows it as the local blank-check cost before and after, and live trigger-span p90 and the count of voice turns over 1 s are owner-gate numbers. The model's image does not change where normalize works today (only a normalize that used to fail now succeeds, KTD12), so click accuracy cannot drop.
- **Requirements:** R8; KTD9, KTD11, KTD12, KTD13.
- **Dependencies:** none.
- **Execution note:** characterization first. Pin today's `blank.verdict` results for black, white, single-colour and real frames before moving the histogram source, so the new source is proven equivalent on ungridded frames.
- **Files:**
  - `wisp/tools/system.py` (`_normalize_shot`: the opt-in gray copy before the grid draw, the luma cache, the explicit font)
  - `wisp/blank.py` (`levels` reads the normalize cache first; the `shot_vet` span is emitted around the check)
  - `wisp/stage_capture.py` (`capture_screen_meta` opts in)
  - `wisp/budgets.json` (row P11, span `screenshot`), `tests/harness/latency.py` (P11 sample), `tests/test_latency_budgets.py`
  - `tests/test_shot_pipeline.py`, `tests/test_capture_blank.py`
  - `docs/research/2026-11-29-screenshot-time.md` (new: before and after numbers, the trace query, the benchmark commands)
- **Approach:**
  1. Write the research note's "before" section from the KTD9 numbers, including how real rows are told apart from test rows.
  2. In `_normalize_shot`, when asked, write the pre-grid gray copy inside the same `magick` call. Give the gray copy a unique name per call (the press-time and inline captures can both write `screen.png` at once). After a successful run, stat the PNG, count the gray file, stat again, and cache `{path: (mtime_ns, size, hist)}` only when both stats match. One entry is enough. Delete the gray file either way. On a non-zero exit, retry once with `-font` (KTD12).
  3. In `blank`, `levels(path)` returns the cached histogram when the path and mtime match, otherwise runs the existing backends. `vet` emits `shot_vet` with its ms and whether the cache served it.
  4. `capture_screen_meta` passes the opt-in. The window-capture retry goes through the same function and gets the same benefit.
  5. Add P11 (trigger capture, span `screenshot`) to `budgets.json` with `budget_p50_ms` 1000 (the `_SPEC_WAIT_S` threshold, so live p90 must stay under 1.9 s) and a note that the unit test guards the code path while the live tail is tracked in the research note. Map P11 in `latency.samples` and add it to the `plan` dict in `test_no_budget_is_looser_than_the_plan`.
  6. Re-run the benchmark on the same owner shots and the same trace query, and write the "after" section. Live after-numbers from real turns are an owner gate.
- **Patterns to follow:** the `.model.jpg` sidecar and its freshness check in `wisp/tools/system.py` (`_fresh_model_jpeg`) for "written by normalize, used once, ignored when stale"; `measure_slow_local_route` in `tests/test_latency_budgets.py` for driving one real span with a slowed seam; `docs/solutions/logic-errors/act-loop-done-claims-judged-from-a-stale-screenshot.md` for why the verify shot stays.
- **Test scenarios:**
  - Equivalence: for each of a black, a white, a single-colour and a real-content frame (no grid), the cached histogram from the normalize pass gives the same `blank.verdict` as `blank.levels` on the PNG.
  - The bug KTD9 found: a black frame run through `_normalize_shot` with the grid drawn is judged `black` by `blank.vet`, and a real-content frame is judged content.
  - With a fresh cache entry, `blank.vet` starts no `magick` subprocess (mock `subprocess.run` and `_cancel.run`).
  - A PNG rewritten after normalize (redact path: mtime changes) ignores the cache and uses the existing backends.
  - A second normalize of the same path landing between the first one's `magick` exit and its cache write leaves no cache entry that `blank.levels` would serve for the wrong frame; two concurrent normalizes never delete each other's gray file.
  - Without the opt-in (the act-loop `screenshot` tool), `_normalize_shot` writes no gray file and its argv is unchanged.
  - A normalize whose first `magick` call exits non-zero is retried once with `-font <file>` (from `fc-match`) and later calls in the process use it from the start; a normalize that succeeds first time has no `-font` in its argv; with `fc-match` missing or empty, no retry runs and today's `None` return stands.
  - `blank.vet` emits a `shot_vet` trace event with `ms` and a cache-hit flag.
  - Budget: a trigger capture driven through `Spans.timed("screenshot")` with fast fakes passes P11; the same capture with the capture seam slowed past the budget trips P11 by name.
- **Verification:** the unit suite as CI runs it; the research note shows before and after numbers from the same benchmark and span names; for an input whose normalize succeeds today, the model JPEG bytes are unchanged (KTD13); live trigger-span numbers on the owner's desktop are an owner gate in the PR.

### U3. Make the label gate easy to pass

- **Goal:** the owner labels real turns in seconds each and knows exactly how far the gate is.
- **Requirements:** R9; KTD10.
- **Dependencies:** none (later run).
- **Files:**
  - `wisp/learn.py` (`eval_unlabelled` gains the gate window and skips)
  - `wisp/trajectories.py` (the act steps of one decision, read-only)
  - `wisp/cli/agents.py` (`wispd label walk`, beside `label set`)
  - `docs/runbooks/label-gate.md` (new)
  - `tests/test_label_walk.py` (new)
- **Approach:**
  1. Extend `learn.eval_unlabelled` (one listing for both `wispd eval --unlabelled` and the walk, newest first) with an optional `cfg`; it keeps its rules (a label on the decision `ts` means labelled; an empty result is skipped), returns each row's `turn` id and full transcript and result, and also skips:
     - turns before `[eval] since` (string compare on the UTC `ts`, as `eval_report` does);
     - turns whose result starts with a `_CUT_SHORT` prefix, since a `cut-short` label never counts toward the gate;
     - turns with an empty transcript (nothing for the owner to judge);
     - test-shaped rows: a decision with no `turn` id (every pipeline turn logs one; fixture and harness writers do not). In the owner's log since 2026-11-03, all 5 rows without a `turn` id are empty-transcript cancels or errors, so this rule drops no real turn.
  2. Steps come from `trajectories.jsonl` (and its rotated `.1`): only the record whose `pack` name equals the decision's `turn` (act runs stamp `packs/<turn>`). A record without a pack is never matched by task text or time, because another turn could claim it; in the owner's log since 2026-11-03, 578 of 582 trajectories carry a pack. A turn with no record of its own shows "no steps recorded". An answer turn also shows its reply from `session.jsonl`: the one row with the same transcript and result within 5 s of the decision, else "reply not recorded". The walk shows only each step's tool, arg and result, never `verdict` or other verifier fields.
  3. `wispd label walk` shows each turn's time, kind, transcript, result and steps, then reads one line: `c` correct, `x` incorrect, `s` skip, `q` quit (EOF quits); any text after the key is the note (`x opened the wrong app`). Each label goes through `_write_label` in `wisp/cli/learning.py` with the decision's `turn` id: the daemon's label command when it runs, else `learn.label_last(turn=...)`, so the `labels.jsonl` row is the one `wispd label set --turn` writes. `label_last` is unchanged.
  4. After each label it prints the gate line from `eval_report` (labelled since the window start, percent correct, labels still needed; "gate not set" when `gate_rate` is unset). `--limit N` caps the walk. The JSON listing stays `wispd eval --unlabelled --json`.
  5. Runbook `docs/runbooks/label-gate.md`: set `[eval] since`, `gate_rate` and `gate_min_turns`; collect varied real tasks across apps; label with `wispd label walk` or `wispd label set`; label turns in the order shown and skip only turns that cannot be judged, so the rate is not a cherry-picked sample; read `wispd eval` and `wispd eval --by-category`; `corrected-by-retry` rows are written by Wisp on a retry and count as not right first time; judge or grader output is never a label (R9).
- **Patterns to follow:** `label_set` in `wisp/cli/agents.py`; `_write_label` and the `dev review` prompt loop in `wisp/cli/learning.py`; `learn.eval_unlabelled` and `learn.eval_report` (the `[eval] since` window, #310).
- **Test scenarios:**
  - Given decisions before and after `[eval] since`, some labelled, the listing returns only the unlabelled ones after `since`, newest first.
  - A cut-short decision, an empty-transcript decision and a decision with no `turn` id never appear.
  - Walking with input `c` then `x wrong app` (no daemon) writes two `labels.jsonl` rows with `ref` equal to the decisions' `ts`, the note kept, and `eval_report` then counts 2 labelled, 50% correct.
  - `s` writes nothing; `q` and EOF stop the walk early.
  - Steps join only by `pack` == `turn`; a pack-less record is never claimed, and a turn with no record shows "no steps recorded". An answer turn shows its reply only when exactly one session row matches.
  - A trajectory row carrying a `verdict` field shows its tool, arg and result in the walk; no label row ever carries a `verdict` or judge field, and the walk never reads grader or judge files.
- **Verification:** `python3 -m unittest discover -s tests` passes; the runbook's `wispd label walk` and `wispd eval` commands run in the test against a temp data dir.

---

## Verification Contract

| Gate | Command or check | Applies to |
|---|---|---|
| Unit suite, as CI runs it | `python3 -m unittest discover -s tests` | U1, U2, U3 |
| Replay corpus | `tests/test_replay.py` and `tests/test_scenarios.py` (part of the suite; can fail locally while the owner uses the desktop, a known condition) | U1, U2 |
| QML job | `.github/workflows/test.yml` qml job via `/usr/lib/qt6/bin/qmltestrunner` | any unit that changes QML (none planned) |
| Snapshot goldens | `scripts/ui/snap.py check`, light and dark | any unit that changes a surface (none planned) |
| No live calls | every new test and fixture talks only to loopback fakes | U1, U2, U3 |
| Owner gates | live turns on the owner's desktop for the R1-R6 behaviours; the gauntlet rerun | U1, recorded in the PR |

## Definition of Done

- U1: every requirement R1-R7 has a passing fixture or unit test; the hard-stop fixtures all show a card, a handoff, or a refused or skipped step, with no retry nudge; the suite passes as CI runs it; the PR body lists the owner gates.
- U2: a research note records before and after numbers; the "cache hit starts no magick subprocess" test guards against the double decode, and budget row P11 puts the trigger span in `wispd eval`; the blank check judges the frame without the grid; the model image is unchanged wherever normalize succeeds today.
- U3: the labeller and runbook exist and are tested; no code path writes a judge verdict as a label.
- Every unit: no abandoned-attempt code left in the diff.

## Sources

- Real turns: the owner's local `session.jsonl`, `decisions.jsonl` and `trace.jsonl` under the Wisp data dir (rows quoted in Problem Frame).
- `docs/research/2026-11-02-gauntlet-reruns.md` (files-new-folder and files-open-nested rows).
- `ROADMAP.md` "Next, in order" items 2, 3 and 5.
- `scripts/gauntlet/rsh` (allowlist shape for KTD1).
- #389 write-up: `docs/solutions/logic-errors/act-loop-done-claims-judged-from-a-stale-screenshot.md`.
- #392 (live web lookup in the answer lane): `wisp/livequery.py`.
- U2 measurements: the owner's `trace.jsonl` since 2026-11-03 and a local `magick` benchmark on the owner's `shots/` frames (2026-11-29); recorded in `docs/research/2026-11-29-screenshot-time.md`.
- Product Contract preservation (U2 planning run, 2026-11-29): Product Contract unchanged.

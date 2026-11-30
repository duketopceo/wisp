---
title: Wisp v1 gate - close the gap - Plan
type: feat
date: 2026-11-27
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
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
- KTD9. **U2 measures first, from spans Wisp already records.** `trace.jsonl` carries `shot_normalize`, `shot_compress`, `llm_call` (with `img_kb`) and `tool_result`; `tests/harness/latency.py` and `wisp/budgets.json` give the budget frame. A local read of November turns already shows `shot_normalize` at a median of 400 ms (p90 1051 ms) and a median of 542 KB of image per act model call, while the screenshot tool span itself is a median of 2 ms; the ~6 s therefore sits in normalization, upload and image tokens, not in `grim`.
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

- **Goal:** screen capture, normalization and image upload take a measurably smaller share of an act turn, with no loss of click accuracy.
- **Requirements:** R8; KTD9.
- **Dependencies:** none (later run).
- **Files:**
  - `wisp/tools/system.py` (`screenshot`, `model_image`, `_model_jpeg`)
  - `wisp/act.py` (`_attach_image`, the #389 verify shot)
  - `wisp/stage_capture.py`
  - `wisp/budgets.json`, `tests/test_latency_budgets.py`, `tests/harness/latency.py`
  - `docs/research/` (a dated measurement note)
- **Approach:**
  1. Measure: from `trace.jsonl`, per act turn, sum `shot_normalize`, `shot_compress`, the screenshot `tool_result`, the trigger capture in `stage_capture`, and `llm_call` latency against `img_kb`; record medians and p90 for the owner's real turns since 2026-11-03 in a research note.
  2. Rank cuts by measured share. Candidates the current numbers point at: normalize once per frame and cache by path; send a smaller JPEG (lower long edge or quality) when the provider downscales anyway; let the #389 verify shot reuse an auto re-observe taken after the same step instead of capturing twice; capture only the focused output on multi-monitor setups.
  3. Land the cuts the numbers justify, each behind the existing grounding and replay tests, and add a budget row so a regression fails CI.
- **Patterns to follow:** `wisp/budgets.json` rows and `tests/test_latency_budgets.py`; `docs/solutions/logic-errors/act-loop-done-claims-judged-from-a-stale-screenshot.md` for why the verify shot exists.
- **Test scenarios:**
  - The normalize step runs once for a frame used by both the re-observe and the verify check.
  - A downscaled model image keeps the printed pixel space consistent with click coordinates (the existing `_img_dims` caption).
  - The latency budget test fails when the screenshot path exceeds the new budget in the replay harness.
- **Verification:** the research note shows before and after medians from the same span names; grounding and replay suites pass.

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
  2. Steps come from `trajectories.jsonl` (and its rotated `.1`): first the record whose `pack` name equals the decision's `turn` (act runs stamp `packs/<turn>`); for a record with no `pack`, the one whose `task` equals the transcript with the nearest `ts` within 120 s. A turn with no match is still walked, with a "no steps recorded" line. The walk shows only each step's tool, arg and result, never `verdict` or other verifier fields.
  3. `wispd label walk` shows each turn's time, kind, transcript, result and steps, then reads one line: `c` correct, `x` incorrect, `s` skip, `q` quit (EOF quits); any text after the key is the note (`x opened the wrong app`). Each label goes through `_write_label` in `wisp/cli/learning.py` with the decision's `turn` id: the daemon's label command when it runs, else `learn.label_last(turn=...)`, so the `labels.jsonl` row is the one `wispd label set --turn` writes. `label_last` is unchanged.
  4. After each label it prints the gate line from `eval_report` (labelled since the window start, percent correct, labels still needed; "gate not set" when `gate_rate` is unset). `--limit N` caps the walk. The JSON listing stays `wispd eval --unlabelled --json`.
  5. Runbook `docs/runbooks/label-gate.md`: set `[eval] since`, `gate_rate` and `gate_min_turns`; collect varied real tasks across apps; label with `wispd label walk` or `wispd label set`; label turns in the order shown and skip only turns that cannot be judged, so the rate is not a cherry-picked sample; read `wispd eval` and `wispd eval --by-category`; `corrected-by-retry` rows are written by Wisp on a retry and count as not right first time; judge or grader output is never a label (R9).
- **Patterns to follow:** `label_set` in `wisp/cli/agents.py`; `_write_label` and the `dev review` prompt loop in `wisp/cli/learning.py`; `learn.eval_unlabelled` and `learn.eval_report` (the `[eval] since` window, #310).
- **Test scenarios:**
  - Given decisions before and after `[eval] since`, some labelled, the listing returns only the unlabelled ones after `since`, newest first.
  - A cut-short decision, an empty-transcript decision and a decision with no `turn` id never appear.
  - Walking with input `c` then `x wrong app` (no daemon) writes two `labels.jsonl` rows with `ref` equal to the decisions' `ts`, the note kept, and `eval_report` then counts 2 labelled, 50% correct.
  - `s` writes nothing; `q` and EOF stop the walk early.
  - Steps join by `pack` == `turn` even when another trajectory has the same task within 120 s; a turn with no trajectory shows "no steps recorded".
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
- U2: a research note records before and after numbers; a budget row guards the result.
- U3: the labeller and runbook exist and are tested; no code path writes a judge verdict as a label.
- Every unit: no abandoned-attempt code left in the diff.

## Sources

- Real turns: the owner's local `session.jsonl`, `decisions.jsonl` and `trace.jsonl` under the Wisp data dir (rows quoted in Problem Frame).
- `docs/research/2026-11-02-gauntlet-reruns.md` (files-new-folder and files-open-nested rows).
- `ROADMAP.md` "Next, in order" items 2, 3 and 5.
- `scripts/gauntlet/rsh` (allowlist shape for KTD1).
- #389 write-up: `docs/solutions/logic-errors/act-loop-done-claims-judged-from-a-stale-screenshot.md`.
- #392 (live web lookup in the answer lane): `wisp/livequery.py`.

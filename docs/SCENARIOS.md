# Scenario corpus (W6)

Turn fixtures under `tests/fixtures/turns/*.json`. Each one is a complete
turn for the replay harness: a fixture WAV, scripted fake models (Jev,
brain, whisper), optional fakes for `cua-driver`, Hyprland, `notify-send`,
and an `expect` block the harness checks. Nothing here touches a live
model, network, `hyprctl` or `cua-driver`.

```
python scripts/replay_turn.py <name>        # one fixture, with timeline
python scripts/replay_turn.py <name> --json
python -m unittest tests.test_scenarios     # whole corpus, under 20 s
```

`chooser.pick` may be a list (cards answered in order, last repeats); `"yes"` / `"done"` pick the card's first option.

`expect` keys (see `tests/harness/runner.py`): `statuses`, `answer`,
`transcript`, `result_prefix`, `error_code`, `error_contains`,
`error_detail_contains`, `tool_calls`, `brain_calls`, `jev_calls`,
`cua_calls`, `steps_contain` (one substring per act step, in order),
`notify_count`, `notify_bodies`, `launch_calls`, `hypr_requests_contain`,
`brain_request_contains` / `brain_request_lacks` (`[[n, "substring"], ...]` against the serialized body of brain request n), `ydotool_calls` (argv of each call to the recording ydotool fake, `fakes.ydotool`), `peer_closed`, `groq_tts_calls` (requests the fake Groq speech endpoint saw), top-level `notify_now` (fixed clock for quiet hours), `brain_fallback_from`, `stop_within_ms` (interrupt to idle,
the P9 budget). `tests/test_scenarios.py` requires every fixture to carry a
`description`, a `scenario` tag and a non-empty `expect`, and requires this
table to list every fixture.

| Fixture | Scenario | What it checks |
|---|---|---|
| `act_click_cua_dsl` | act click via cua | Act route: click 10 20 through the fake cua-driver, then done with a check against a fake proof reader. |
| `act_false_done_dsl` | act done claim contradicted by its own step (dsl) | DSL form of act_false_done on act engine v3: launch(foot) only refocuses a running terminal, the done claim is nudged once, and the repeat ends UNPROVEN with could-not-confirm, not the ACTED of the v2 fixture. |
| `act_no_check_dsl` | act done with no check is unproven (dsl) | Act engine v3: the launch runs, then `done` carries no check. It is asked for one once, the repeat ends UNPROVEN because no check was given. |
| `act_open_mail_dsl` | open mail in browser (dsl) | DSL form of act_open_mail on act engine v3: the model streams `open "mail"` then `done shows "Inbox"`; same launch stub and expectations as the v2 fixture, with a fake proof reader showing the new window. |
| `answer_draw_timed` | drawings timed to speech | Answer route with voice on and a fake TTS that takes 300 ms per sentence: the brain streams two sentences, the first with a [RING], the second with a [POINT] and an [ARROW]. `drawings` grows 1 then 2 while speaking (the second only after the first sentence has played), `points` arrives with the second; no tag reaches the answer and both lists are empty at done. |
| `answer_groq_voice` | groq talk-back timed to audio | Answer route with Groq talk-back: a fake `/audio/speech` returns a 400 ms then a 300 ms WAV and a fake player sleeps each WAV's real length. The brain streams two sentences, each with its own [POINT] tag; one request per sentence, `points` grows 1 then 2 and the second point arrives only after the first WAV's real duration (>= 350 ms). |
| `answer_points_timed` | points timed to speech | Answer route with voice on and a fake TTS that takes 300 ms per sentence: the brain streams two sentences, each with its own [POINT] tag. `points` grows 1 then 2 while speaking, the second point arriving only after the first sentence has played; no event carries both early. |
| `ask` | answer | Answer route: Jev routes to answer, brain streams a reply. Characterization baseline of today's pipeline. |
| `ask_selection` | answer with the selection | Answer route with a press-time selection: it reaches the brain as a quoted data block (B22). |
| `ask_selection_injected` | selection is data | A selection that tries to give orders is delivered as data and routing is unchanged (B22). |
| `ask_u1_no_confirm_claim` | U1 loosened: answer persona | Answer-lane request no longer tells the model it clicks or types 'after they confirm', and carries the no-refuse, no-offer rule. |
| `brain_down` | brain down | Answer brain returns 500 and no fallback is configured: the turn ends in error with error_code brain_down (U7). No canned answer. |
| `brain_fallback` | brain fallback | Primary answer brain returns 500; [brain] fallback names a second fake brain which answers. Trace records fallback_from (U7). |
| `budget_blocked` | budget blocked | W14: `[budget] daily_usd = 0` with `gate_primary = true` and a paid primary brain. The cap gates the primary too: no request is made and the turn ends in error with error_code budget_exceeded. |
| `budget_fallback_skipped` | budget blocked | W14 reconciled policy: at the cap a paid FALLBACK is skipped but the primary still runs. The free primary returns 500, the paid fallback is refused before any request, the turn ends brain_down naming the skipped entry. |
| `cancel_mid_act` | cancel mid-act | Act route: the fake cua-driver click hangs; the user stop lands mid-call. W9: the guard/cancel path ends the turn INTERRUPTED within 150 ms of the stop and no further step runs. |
| `cancel_mid_stream` | cancel mid-stream | Cancel fires while the answer is still streaming. U9: the stream stops promptly, the brain socket closes, no further deltas publish and the turn ends idle with error_code cancelled. |
| `fast_path_answer` | fast path plain question | Default router: 'what does this error mean' is a plain question, so the fast path sends it to the answer handler in one brain call. No Jev call and no act loop (the result is ANSWERED, not ACTED). |
| `fast_path_launch` | fast path launch | Default router: 'open firefox' is a bare launch of a catalogued app, so the regex fast path launches it directly. No Jev call and no brain call (the act loop never starts). |
| `lang_de` | multilingual | German heard by auto detection (B23). |
| `lang_es` | multilingual | Spanish heard by auto detection: transcript kept, reply rule in the answer prompt, Spanish voice (B23). |
| `lang_fr` | multilingual | French pinned (B23). |
| `lang_ja` | multilingual | Japanese heard by auto detection (B23). |
| `lang_pt_br` | multilingual | Brazilian Portuguese pinned in [stt] language (B23). |
| `lang_unsupported` | multilingual | [stt] language names a language the speech service cannot transcribe: the turn ends at once with a spoken reason, no brain call (B23). |
| `lang_voice_fallback` | multilingual | Spanish heard but the custom voice command takes no {lang}: the default voice is used and the fallback is recorded (B23). |
| `notify_error_toast` | notify paths | Brain down with the notify fake installed: the error turn raises an error toast. |
| `notify_outside_quiet` | notify paths | Control for notify_quiet_hours: same 22:00-07:00 window, fixed clock 12:00 is outside it, so the toast is sent. |
| `notify_quiet_hours` | notify paths | Same turn inside [notify] quiet hours (22:00-07:00, fixed clock 23:30 via notify_now): the toast is suppressed, nothing reaches notify-send. |
| `notify_success_toast` | notify paths | Answer turn with the notify fake installed: one success toast reaches notify-send. |
| `offline_all` | offline daemon | Every model endpoint is down (STT, Jev, brain): the turn ends in a clean error, nothing leaves loopback. |
| `retired_endpoint_down` | retired endpoint down | The retired decision endpoint answers 503, but nothing calls it: a bare launch of a catalog app takes the fast path, launches and ends done, never in error. The error-path copy for a genuine outage lives in `brain_down`. |
| `retired_endpoint_slow` | retired endpoint slow | The retired decision endpoint would reply after 2 s, but nothing calls it: a plain question takes the fast path and the brain streams the answer without waiting. |
| `stt_failure` | STT failure | Whisper answers 500: the turn ends in error before routing; Jev and the brain are never called. |

## Pending

- **agent spawn** (P8 agent ack): `agents.spawn` forks a process; needs an
  agent fake first.

## Latency

`wispd latency --baseline` shows the fake-backed budget baseline measured
over `ask`, `act_click_cua`, `cancel_mid_act`, `brain_down` and `retired_endpoint_down`
(`docs/baselines/latency-harness.json`).

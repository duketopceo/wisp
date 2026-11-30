# Screenshot time, 2026-11-29 (gate U2)

Plan: `docs/plans/2026-11-27-0317-feat-wisp-v1-gate-close-the-gap-plan.md`, unit U2 (KTD9, KTD11-KTD13). No model calls were made: the numbers come from the owner's existing trace and a local benchmark of the capture pipeline on the owner's own screenshots.

## Before: where the time went

Source: `~/.local/share/wisp/trace.jsonl`, rows since 2026-11-03.

**Filter test rows out first.** The unit suite writes into the live `trace.jsonl`: turn `sys`, synthetic frames such as 10336x2880 at 91 KB. Count only `shot_normalize` rows with `in_kb >= 200`, and only spans from turns that also carry an `stt` span (a spoken turn). Without this filter the medians come out wrong; the first read in the plan did not apply it.

| Span (real rows) | n | p50 | p90 | max |
|---|---|---|---|---|
| `screenshot`, trigger wait in voice turns | 44 | 9 ms | 2501 ms | 5243 ms |
| `shot_normalize`, resize + grid + PNG + JPEG | 126 | 488 ms | 1512 ms | 4289 ms |
| screenshot tool `tool_result` in act turns | 55 | 13 ms | 1007 ms | 1787 ms |
| act `llm_call` image payload | 58 | 593 KB | 1110 KB | 1289 KB |
| act `llm_call` latency | 44 | 762 ms | 1775 ms | 5670 ms |

17 of the 44 voice turns waited over 1 s for the trigger screenshot.

**The cost no span showed.** Every trigger capture (`stage_capture._vetted_b64`, press-time speculative or inline) runs the B28 blank-frame check, `blank.vet`. Its `magick ... -format %c histogram:info:-` call decodes the whole frame a second time and prints every distinct colour:

| Frame | normalize | blank check | total |
|---|---|---|---|
| 3440x1440 (ultrawide, scale 1) | 445 ms | 2567 ms | 3012 ms |
| 3456x2160 to 1728x1080 (laptop, scale 2) | 333 ms | 973 ms | 1306 ms |

When the press-time capture is not ready within `_SPEC_WAIT_S` (1 s), the turn starts a second, inline capture. That second capture is the trigger span's tail.

**Two defects found on the way.**

- `blank.vet` judged the frame after the coordinate grid was drawn. A black 1728x1080 frame plus grid reads as content (`blank_reason` returns `''`), so B28 never fired on a gridded frame.
- With ImageMagick 7.1.2-36 (installed 2026-11-20), `-draw "text ..."` without `-font` fails in the owner's shell and in the test sandbox (`unable to read font (null)`). The whole normalize command then exits non-zero: no resize, no grid, no model JPEG. Daemon rows after 2026-11-20 still show successful normalizes, so the daemon environment seems unaffected; that is an owner gate.

## What changed

- The normalize pass, when the trigger capture asks, writes an 8-bit gray copy of the resized frame before the grid is drawn, in the same `magick` process. It counts that copy into the blank check's cache, keyed by the PNG's mtime and size. `blank.vet` reads the cache and starts no second `magick`. A frame rewritten afterwards (redaction) misses the cache and takes the old path.
- The gray copy has a unique name per call, and the cache is written only when the PNG did not change while the copy was counted, so concurrent press-time and inline captures cannot cross.
- When a normalize command fails, it is retried once with a font from `fc-match`, which is then kept for the process. A normalize that works today runs the same command as before.
- `blank.vet` emits a `shot_vet` trace span (`ms`, `cached`, `blank`), so this cost can be seen in the trace from now on.
- Budget row P11 (`screenshot` span, 1000 ms p50; p90 limit 1.9 s) puts the trigger wait into `wispd eval`.

## After

The same owner frames go through the real `_normalize_shot` and `blank` code. "Before" is normalize plus the old histogram; "after" is normalize with luma plus the cached verdict. Medians of 5 runs:

| Frame | before | after | change |
|---|---|---|---|
| 3440x1440 | 3012 ms | 509 ms | -83% |
| 1728x1080 | 1306 ms | 369 ms | -72% |

- The blank verdicts match on both frames.
- The model JPEG is byte-identical with and without the gray copy (sha256 compared).
- The on-disk PNG has 0 differing pixels (`magick compare -metric AE`); only its metadata timestamps differ.
- The model's image is unchanged (KTD13), so click accuracy cannot move.

## Not cut, and why

- **The model image:** p50 593 KB per act call. Lower JPEG quality, a smaller long edge, or a capture of the focused output only would all change what the model sees. Proving that clicks still land needs live grounding runs. Revisit with an owner-run grounding comparison.
- **Normalize itself:** p50 488 ms, p90 1512 ms. Its p90 is still above `_SPEC_WAIT_S`, so some turns may still fall through to a second inline capture. Waiting for an in-flight press-time capture instead is deferred; revisit if the live P11 numbers stay red.

## Owner gates

- After a few days of real turns, read the P11 row (`wispd eval`) and count the voice turns whose `screenshot` span is over 1 s. Before this change: 17 of 44, p90 2501 ms.
- Confirm that daemon `shot_normalize` rows carry `"font_fallback": false`, which means the default font works in the daemon environment.
- A truly black or protected window now triggers B28's window retry, then its text fallback or "I can't see that window". Previously the grid hid such frames.

## Reproduce

Trace query, as one Python snippet over `trace.jsonl`:

- normalize: `step == "shot_normalize"` and `data.in_kb >= 200`;
- trigger wait: `step == "screenshot"` in turns that have a `step == "stt"` row;
- image payload: `step == "llm_call"`, `data.img_kb`.

Benchmark: copy a raw frame, then call `wisp.tools.system._normalize_shot(path, levels=...)` with `points.monitors` and `points.logical_bbox` patched to the frame's logical size. Time it, then time `blank.blank_reason(path)` (after) or `blank.verdict(blank._magick_levels(path))` (before).

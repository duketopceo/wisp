# Skydive, OpenSky, and the December 2026 open-source wave

**Date:** 2026-12-18 (read from public announcements and GitHub; star counts approximate on that date).  
**Purpose:** Competitive landscape for desktop voice + computer-use assistants.  
**Wisp stance (updated 2026-12-25):** Reuse MIT and Apache-2.0 code or prompt text where it fits, with credit. Keep each license and source commit in [`THIRD_PARTY_NOTICES.md`](../../THIRD_PARTY_NOTICES.md), and mark changed Apache-2.0 files. Take nothing from closed products.  
**Related:** Freefall deep-dive notes are being prepared on branch `feat/freefall-uplift` (study of `walidboulanouar/freefall`).

---

## OpenAI Skydive (closed source)

| Field | Detail |
|---|---|
| **What** | Live desktop assistance inside the **ChatGPT desktop app**: streaming voice + continuous desktop video fed to **GPT-6.1 Terra**, which can act before the user finishes speaking. |
| **Launch** | Announced **2026-12-14**; **Windows 10/11** support called out **2026-12-18**. |
| **Platforms** | macOS **26+**, Windows 10/11. **No Linux** desktop client for this feature. |
| **Access** | **ChatGPT Pro** or **Business Premium** (paid tier gate). |
| **Interaction** | Mid-action **voice and text steering**; **instant pause** when the user moves the mouse or types (takeover); on-screen **teaching annotations**; **double-Esc** hard stop; two-stage **real-time safety** checks before risky actions. |
| **Capture model** | Continuous **live desktop video** into the model (high bandwidth + privacy surface vs per-turn stills). |

**Primary sources (read 2026-12-18):**

- Product announcement: [Meet Skydive](https://openai.com/index/meet-skydive/)
- Feature docs: [Skydive — ChatGPT Help](https://learn.chatgpt.com/docs/features/skydive)

### What Skydive does not offer (Wisp opening)

- No **Linux** / Hyprland / Omarchy integration.
- **Vendor lock-in** to ChatGPT subscription and OpenAI models.
- **Closed source** — no self-host, audit, or fork of the assistant stack.
- AGPL users cannot ship a derivative of Skydive itself; they can only compete on product values (open stack, BYOK, local models, transparent trust docs).

---

## Open-source “Skydive wave” (2026-12-14 – 2026-12-18)

Public repos that rose quickly after Skydive; licenses noted for compatibility with Wisp (AGPL-3.0). Star counts are indicative only (read 2026-12-18).

| Project | License | Stars (approx.) | Platforms | Notes |
|---|---|---:|---|---|
| [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall) | MIT | ~30.7k | macOS | Reference UI/voice loop; Wisp already studied on `feat/freefall-uplift` |
| [saadkamal/opensky](https://github.com/saadkamal/opensky) | MIT | ~5.7k | macOS, Windows, Linux (Electron) | Explicit **Omarchy/Hyprland** path: `grim`, `wtype`, `wlrctl` — [linux.md](https://github.com/saadkamal/opensky/blob/main/docs/linux.md) |
| [lymvista/DeskDive](https://github.com/lymvista/DeskDive) | MIT or Apache-2.0 | ~3.3k | Linux Wayland, Windows, macOS | Rust implementation |
| [OnlyTerp/TerpPilot](https://github.com/OnlyTerp/TerpPilot) (added 2026-12-25) | Apache-2.0 | — | Windows 11, early macOS app | Python; proof before done, early short commands, scoring by the window |
| [bigai-nlco/Doppio](https://github.com/bigai-nlco/Doppio) | MIT | macOS | Full-duplex voice with interrupts |
| [EschatiaLabs/localdive](https://github.com/EschatiaLabs/localdive) | Apache-2.0 | — | Local-focused stack |

**Direct Omarchy competitor:** **OpenSky** documents the same Linux tooling Wisp already uses for capture and injection; it is the closest apples-to-apples OSS entrant on Hyprland, though it ships as Electron rather than a resident Quickshell + `wispd` daemon.

---

## Wisp today (baseline vs gaps)

Wisp already ships pieces of this problem space:

| Theme | Wisp today | Gap vs Skydive / OpenSky wave |
|---|---|---|
| Linux / Omarchy | Full `wispd` + Quickshell plugin | — (advantage) |
| Model choice | OpenRouter BYOK; optional local `[local] enabled` | — (advantage) |
| Stop / interrupt | `Esc` during act/choice; hold key barge-in; `wispd interrupt` | No **double-Esc** chord; steering during act is partial (voice pick / interrupt, not full mid-action replan) |
| Takeover pause | `realinput` watch + pointer takeover detection during drive | Not marketed as “instant pause on any mouse/key”; tuning + UX parity |
| Capture | Press-time + per-act-step screenshots (JPEG to model) | No continuous video; opportunity for **change-triggered** capture to cut idle bandwidth |
| Teaching | Walkthroughs, ink, cursor buddy, `[POINT]` | Annotation language overlap with Skydive teaching mode |
| Safety | Policy tiers, confirm cards, CUA audit, `docs/TRUST.md` | Skydive’s **two-stage real-time** checker is a product pattern to study, not copy |
| Docs | `docs/PRIVACY.md`, generated `docs/TRUST.md` | Keep expanding for assistant-class expectations |

---

## Takeaways for Wisp

Current plan: [`2026-12-25-0115-feat-wisp-skydive-control-plan.md`](../plans/2026-12-25-0115-feat-wisp-skydive-control-plan.md). It lists what comes from OpenSky, TerpPilot and DeskDive.

1. **Mid-action steering + takeover pause** — While the act loop runs, accept short voice/text corrections without ending the turn; pause injection immediately on user mouse/keyboard activity (extend barge-in + `realinput` semantics).
2. **Change-triggered screen capture** — Prefer new frames when the desktop meaningfully changes (window focus, title, major damage regions) instead of unconditional per-step full grabs where safe (see `docs/research/2026-11-29-screenshot-time.md`).
3. **Pointer speed + custom instructions** (deferred) — Double-Esc was dropped on 2026-12-25, because one Esc already stops a running task. Expose pointer motion speed for guide/drive modes; user-level “custom instructions” block wired like MEMORY but scoped to act/answer persona (config + docs, not hidden preset).
4. **Clear safety/privacy docs** — One-page “what leaves the machine” aligned with Skydive-class user expectations; keep `docs/TRUST.md` generated from code.

Roadmap units: [`ROADMAP.md`](../../ROADMAP.md) Phase 0b (reliable control) and Phase 1b (Skydive-class interaction parity).

---

## Follow-up

- Land detailed Freefall comparison from `feat/freefall-uplift` as a sibling note or appendix.
- Track OpenSky `docs/linux.md` for Hyprland bind and tool drift (competitor QA).
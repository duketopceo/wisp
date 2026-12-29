# Isolated test session

A second, invisible Hyprland instance that the gauntlet and the click
probe can drive without touching the owner's desktop. Its input,
screenshots and windows never reach the live session.

    python scripts/isolated_session.py start     # launch + canary
    python scripts/isolated_session.py status    # JSON; exit 1 when down
    python scripts/isolated_session.py canary    # re-run the input canary
    python scripts/isolated_session.py smoke     # the gate (see below)
    python scripts/isolated_session.py stop      # idempotent

Then drive it:

    python scripts/gauntlet.py --session isolated ...
    python scripts/click_probe.py --session isolated --live ...

Both read the env file `start` wrote (default
`$XDG_STATE_HOME/wisp-isolated/isolated.env`, override with
`--isolated-env` or `WISP_ISOLATED_ENV`) and refuse to run without it.

## What it is

- **Mode: nested-hidden (default).** Hyprland 0.56.2 / aquamarine 0.15.0
  has no `AQ_BACKENDS` (its variables are `AQ_DRM_DEVICES`,
  `AQ_FORCE_LINEAR_BLIT`, `AQ_LIBINPUT_NO_PLUGINS`, `AQ_MGPU_NO_EXPLICIT`,
  `AQ_NO_ATOMIC`, `AQ_NO_KMS_REQUIREMENT`, `AQ_NO_MODIFIERS`); with no
  parent socket it falls to DRM/libseat and aborts with
  `CBackend::create() failed!`. So the instance runs as a client of the
  live compositor: only the Hyprland process gets `WAYLAND_DISPLAY` set to
  the ABSOLUTE live socket. Its window opens on live workspace 3 or 4,
  without focus (see "Nothing takes attention on the live desktop").
  `--mode headless` (`AQ_BACKENDS=headless`, no parent socket) exists
  only for a future aquamarine: it is refused unless
  libaquamarine contains `AQ_BACKENDS`. Neither mode tries DRM on
  purpose; nothing starts from a tty; start refuses when the instance
  signature equals the live one.
- **Environment:** the OUTER environment (what the private bus inherits as
  its activation environment) is the instance environment: private
  `XDG_RUNTIME_DIR` (mode 0700, under `/tmp/wi-*`), `WAYLAND_DISPLAY=
  wayland-1` relative to it; `DISPLAY`, the live signature,
  `HYPRLAND_CMD`, `NOTIFY_SOCKET` and the live bus address are dropped;
  `HYPRLAND_NO_SD_VARS=1`, `HYPRLAND_NO_SD_NOTIFY=1`,
  `HYPRLAND_NO_CRASHREPORTER=1`. Config: `scripts/isolated_session/
  hyprland.lua` (xwayland off, the owner's keyboard ignored: a Super key
  held during `start` used to stay held inside, and Enter then arrived as
  Super+Enter for the whole session).
- **Private bus:** `dbus-run-session --config-file=<runtime>/dbus.conf`,
  a minimal config with no includes and at most one service directory,
  our own, holding the accessibility bus launcher. Nothing else can be
  activated (keyring, portals, gvfs). Apps that expect a
  session service (nautilus helpers, say) simply run without it.
- **Browsers** the launcher, sandbox and click probe start use
  `--password-store=basic`, so Chromium never asks a keyring.
- **Outputs:** two headless outputs created with
  `hyprctl output create headless` and shaped like the owner's layout:
  3456x2160 at scale 2 (at 0,0) and 3440x1440 at scale 1 (at 1728,0).
  In nested mode the backend's own output (`WAYLAND-1`) is then disabled.
- **Monitors:** start polls each output until it reports the requested
  size and scale, for up to 10 s, then fails.
- **Env file:** signature, wayland display, runtime dir, bus address,
  output names and the live signature the instance must differ from.
  Mode 0600, `KEY=value` lines (shell-sourceable).
- **Stop:** `hl.dispatch(hl.dsp.exit())` on the INSTANCE socket, then, if
  it is still up, SIGTERM/SIGKILL of the process group `start` created
  (verified to be our `dbus-run-session` leader). Never `pkill` by
  pattern.

## Accessibility and settings

Chromium reads `org.a11y.Status IsEnabled` once, at startup, and exposes
no elements when it is off. `start` sets it on the private bus with
`busctl`, before any app (the canary's browser included), and reads it
back. If it cannot, `start` fails with the reason.

The accessibility launcher saves that switch to GSettings. The private
session runs with `GSETTINGS_BACKEND=memory`, so the write stays in
memory and never reaches the owner's dconf. As proof, `start` reads the
owner's `org.gnome.desktop.interface toolkit-accessibility` before
launch and compares it after start and at `stop`. A change, or a value
that cannot be read before launch, is a failure. A change exits 4, and
`remote.sh` then stops without a retry, because a retry would take the
changed value as its new starting point.

The setting alone shows Chromium's window but no page elements. The
sandbox browser therefore starts with `--force-renderer-accessibility`,
on both arms of a benchmark, and `run.json` records it as
`browser_proof`. A Firefox sandbox browser gets no flag and records
`null`.

## Nothing takes attention on the live desktop

The nested window opens on live workspace 3 or 4 from its first frame. It
never gets focus, and the cursor and the visible workspace do not change.

- `start` picks the one that is not on screen, and the emptier one if both
  are free. It skips one that holds a fullscreen window, because a new
  window would end that. If neither is left it refuses to start.
- It asks the live compositor to run a one-line shell command with the
  launch rules `workspace = "N silent"`, `no_initial_focus` and
  `suppress_event`. That command only writes its `HL_EXEC_RULE_TOKEN` to
  the private runtime directory. The nested Hyprland then starts with that
  token, so the rules apply to its window and to no other.
- Hyprland drops such a rule once it is used, or after one minute (checked
  against the 0.57.2 source). No lasting rule is added.
- Without a token nothing is opened. If the window still lands elsewhere
  or has focus, or its workspace came on screen meanwhile, `start` fails
  and closes it.

The canary compares the live cursor just before and just after its click.
It first waits for the mouse to rest. If the cursor moved anyway, it
clicks another spot in the same window, up to three times, instead of
restarting the session, and prints each retry. A click that leaks every
time moves the cursor each time and still fails. A leak that happens only
once looks the same as the owner's mouse, so read the printed retries.

## The live-session leak (found live, fixed)

The first live run of `canary` opened the marker browser in the instance,
and an "OmaSeal" `gcr-prompter` dialog appeared on the LIVE session,
spawned by the owner's `systemd --user` with the private bus and the
parent socket in its environment. Cause: the private bus inherited the
nested Hyprland's environment (which must point at the live socket), and a
Secret Service request from the browser got bus-activated. The live
systemd environment was unchanged. Fixes: the bus inherits the instance
environment (the absolute live socket reaches only the Hyprland process);
the bus config lists no outside service dirs; browsers use
`--password-store=basic`. How an activation on the private bus reached
`systemd --user` is not proven offline; the activation-free bus is the
block, and smoke's `bus-no-activation` and `live-clients-unchanged` checks
guard it. `canary` and `smoke` fail if ANY client appears on the live
session after `start` (other than the hidden nested window); they only
report it (class, title, address) and never close or interact with it.
Note this also trips on a window the owner opens meanwhile.

## Input is instance-scoped

With the run-copy key `[dev] isolated_session` on (set by the drivers,
never by an agent: it is a safety key), wisp's input goes only to the
compositor named by `WAYLAND_DISPLAY`:

| Action | Isolated path |
|---|---|
| move, click | the bundled `zwlr_virtual_pointer_v1` client (`wisp/vpointer.py`, stdlib only) |
| scroll | the same client's axis events |
| keys, typing | `wtype` on the instance socket |
| `ydotool`, `cua`, `hyprcursor`, `wlrctl` | **refused** (uinput reaches the whole seat) |

A refused path returns `REFUSED (isolated session: ...)` to the act
loop; there is no fallback to a live-seat injector, and no degrade to
guide mode.

## The sandbox terminal

The sandbox opens the desktop's default terminal
(`xdg-terminal-exec --print-id`, else the first entry of
`~/.config/xdg-terminals.list`). If that is unknown or missing, it tries
alacritty, ghostty, kitty, foot, xterm, in that order.

Only that terminal's font and colour settings are rewritten into the
sandbox home, from an allowlist of keys, so shells, launchers and key
bindings are never copied. Includes are followed only into the
terminal's own config directory and its theme files. xterm copies
nothing. No fontconfig file and no user-installed font is copied, so a
generic family such as `monospace` or a font under
`~/.local/share/fonts` may render differently. The terminal and
configured font are in `report.md` and `run.json` of each run.

## The canary

`canary` opens a marker window in the instance, clicks its centre
through the virtual-pointer client, then asserts the window saw the
click, the live cursor position did not move and no new client appeared
on the live session since `start`. `start` runs it last, and the drivers run it before
the first case.

## The smoke gate

`smoke` is the first live action of the whole post-training plan.
Nothing else runs live until it passes. It checks: session start (nested-hidden);
the private bus config lists no service dirs but its own; both
modes and scales; `grim -o` on each output is not all black; the
canary; `wtype` reaches only the instance; a sandbox browser and file
manager open on the private bus; no new client on the live session; the owner's `systemctl --user
show-environment` and `wispd.service` state are byte-identical before
and after (R7; dbus-broker mirrors systemd's environment as its
activation environment); and a soak (`--soak-seconds`, default 1800)
during which the instance stays up with both outputs; and the owner's
accessibility setting still has the value it had before `start`.

If a check fails, the output names it. Fallbacks, in order (KTD5), to be
added only if smoke fails: Hyprland nested in a headless weston, then a
QEMU/KVM guest.

## Offline vs live

Everything above is covered by offline tests with fakes
(`tests/test_isolated_session.py`, `tests/test_vpointer.py`,
`tests/test_isolated_input.py`). The launch flags, the headless output
flow, the `hl.monitor` Lua call and the marker-window probes have not
been run against a real compositor; `smoke` is the live check.

Live smoke command (from the owner's Hyprland session, with its own
`WAYLAND_DISPLAY`, `XDG_RUNTIME_DIR` and `HYPRLAND_INSTANCE_SIGNATURE`):

    python scripts/isolated_session.py smoke --soak-seconds 0

then, once that passes, without `--soak-seconds 0` for the 30-minute soak.

## Unattended runs on a separate host

`scripts/gauntlet/remote.sh` runs the gauntlet on another machine so the
owner's desktop is never used:

    WISP_GAUNTLET_HOST=<host> scripts/gauntlet/remote.sh --ref <branch> -- \
        --repeats 3 --profiles openrouter --cap 10

It syncs the host checkout (`~/wisp-gauntlet`) to the ref, starts the
isolated session there (nested mode from the host's logged-in Hyprland
seat when its aquamarine has no `AQ_BACKENDS`), runs the gauntlet with
`--session isolated`, stops the session and copies the run directory to
`~/.local/share/wisp-gauntlet/runs/`. It copies only the run this call
made. The gauntlet writes its run id to a file when the first case
starts; with no id (no case ran, or a ref that predates this) nothing is
copied and the exit code is never 0. A failed `stop` also fails a clean
run. If the connection drops, the script says so and names the id file on
the host, where the run may still be going. The eval key is read locally
(`omaseal get openrouter orchestral`, or `$WISP_GAUNTLET_KEY_CMD`) and
sent only over the ssh stdin pipe; the host stores no secret. With
`--repeats N` the report adds a per-case pass rate and spread table and
writes `stats.jsonl`.

#!/usr/bin/env bash
set -euo pipefail

host="${WISP_GAUNTLET_HOST:-}"
ref="origin/master"
checkout="${WISP_GAUNTLET_CHECKOUT:-wisp-gauntlet}"
repo="${WISP_GAUNTLET_REPO:-https://github.com/duketopceo/wisp.git}"
key_cmd="${WISP_GAUNTLET_KEY_CMD:-omaseal get openrouter orchestral}"
local_runs="${WISP_GAUNTLET_LOCAL_RUNS:-$HOME/.local/share/wisp-gauntlet/runs}"

die() { echo "remote.sh: $*" >&2; exit 2; }

while [ $# -gt 0 ]; do
  case "$1" in
    --host) [ $# -ge 2 ] || die "--host needs a value"; host="$2"; shift 2 ;;
    --ref) [ $# -ge 2 ] || die "--ref needs a value"; ref="$2"; shift 2 ;;
    --) shift; break ;;
    -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
    *) break ;;
  esac
done

[ -n "$host" ] || die "no host: pass --host or set WISP_GAUNTLET_HOST"
[[ "$host" =~ ^[A-Za-z0-9._@:-]+$ ]] || die "bad host name"
[[ "$host" != -* ]] || die "bad host name"
[[ "$ref" =~ ^[A-Za-z0-9._/-]+$ ]] || die "bad ref"
[[ "$checkout" =~ ^[A-Za-z0-9._/-]+$ ]] || die "bad checkout path"
[[ "$repo" =~ ^https://[A-Za-z0-9._/-]+$ ]] || die "bad repo url"

gargs=""
for a in "$@"; do gargs+=" $(printf '%q' "$a")"; done

key="$(bash -c "$key_cmd" 2>/dev/null)" || die "could not read the eval key"
[ -n "$key" ] || die "the eval key is empty"

ssh_opts=(-o BatchMode=yes -o ConnectTimeout=20)

rbash() {
  local b64
  b64="$(printf '%s' "$1" | base64 -w0)"
  ssh "${ssh_opts[@]}" "$host" "bash -c 'eval \"\$(printf %s $b64 | base64 -d)\"'"
}

rbash "set -e
[ -d \"\$HOME/$checkout/.git\" ] || git clone -q --filter=blob:none '$repo' \"\$HOME/$checkout\"
cd \"\$HOME/$checkout\"
git fetch -q origin
r='$ref'
r=\"\${r#origin/}\"
git fetch -q origin \"\$r\"
git checkout -q --detach FETCH_HEAD
git log --oneline -1" </dev/null || die "could not sync the host checkout"

run_id_file=".local/share/wisp-gauntlet/run-id.$$-$(date +%s)-$RANDOM"

remote_script="set -u
cd \"\$HOME/$checkout\"
IFS= read -r k
export XDG_RUNTIME_DIR=\"/run/user/\$(id -u)\" WAYLAND_DISPLAY=wayland-1 XDG_SESSION_TYPE=wayland
export HYPRLAND_INSTANCE_SIGNATURE=\"\$(ls -t \"\$XDG_RUNTIME_DIR/hypr\" | grep -v lock | head -1)\"
up=0
for i in 1 2 3; do
  s=0
  python3 scripts/isolated_session.py start >&2 || s=\$?
  if [ \$s = 0 ]; then up=1; break; fi
  [ \$s != 4 ] || exit 4
  s=0
  python3 scripts/isolated_session.py stop >&2 || s=\$?
  [ \$s != 4 ] || exit 4
done
[ \"\$up\" = 1 ] || exit 2
rc=0
mkdir -p \"\$HOME/.local/share/wisp-gauntlet\"
WISP_GAUNTLET_RUN_ID_FILE=\"\$HOME/$run_id_file\" \\
OPENROUTER_API_KEY=\"\$k\" python3 scripts/gauntlet.py --session isolated$gargs || rc=\$?
unset k
s=0
python3 scripts/isolated_session.py stop >&2 || s=\$?
[ \$s != 4 ] || rc=4
[ \$s = 0 ] || [ \$rc != 0 ] || rc=\$s
exit \$rc"
rc=0
printf '%s\n' "$key" | rbash "$remote_script" || rc=$?
unset key

fail_copy() {
  echo "remote.sh: $1; the run's id is in ~/$run_id_file on the host" >&2
  [ "$rc" != 0 ] || rc=1
  exit "$rc"
}

[ "$rc" != 255 ] || fail_copy "lost the connection, the run may still be going"
run_id="$(rbash "f=\"\$HOME/$run_id_file\"
[ ! -f \"\$f\" ] || cat \"\$f\"" </dev/null)" \
  || fail_copy "could not read the run id"
if [[ "$run_id" =~ ^gauntlet-[A-Za-z0-9._-]+$ ]]; then
  mkdir -p "$local_runs"
  rbash "tar -C \"\$HOME/.local/share/wisp-gauntlet/runs\" -cf - $run_id" \
    </dev/null | tar -C "$local_runs" -xf - \
    || fail_copy "could not copy $run_id"
  rbash "rm -f \"\$HOME/$run_id_file\"" </dev/null \
    || echo "remote.sh: left ~/$run_id_file on the host" >&2
  echo "run copied to $local_runs/$run_id" >&2
else
  echo "remote.sh: no case ran (exit $rc); nothing copied" >&2
  [ "$rc" != 0 ] || rc=1
fi
exit "$rc"

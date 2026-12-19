#!/bin/sh
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
src="$root/assets/icons/app"
out="${1:-$root/assets/icons/hicolor}"
command -v resvg >/dev/null || { echo "build_app_icon: resvg not found" >&2; exit 1; }

mkdir -p "$out/scalable/apps"
cp "$src/wisp.svg" "$out/scalable/apps/wisp.svg"
for n in 16 24 32 48 64 128 256 512; do
  dir="$out/${n}x${n}/apps"
  mkdir -p "$dir"
  if [ -f "$src/hint/$n.svg" ]; then in="$src/hint/$n.svg"; else in="$src/wisp.svg"; fi
  resvg -w "$n" -h "$n" "$in" "$dir/wisp.png"
  if command -v oxipng >/dev/null; then oxipng -q --strip all "$dir/wisp.png"; fi
done
echo "wrote $out"

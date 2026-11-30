#!/usr/bin/env bash
# macOS app icon (U5): square master → .icns via iconutil.
# Apple's current spec is a square, 1024×1024 layered artwork; the system
# applies the rounded-rectangle mask (HIG: App Icons).
#
#   SRC=...   SVG or PNG master (default: the shipped app SVG)
#   OUT=...   where the .icns lands (default: inside Wisp.app)
set -euo pipefail

SRC="${SRC:-assets/icons/hicolor/scalable/apps/wisp.svg}"
OUT="${OUT:-build/Wisp.app/Contents/Resources/wisp.icns}"
WORK="${WORK:-build/icon}"
MASTER="$WORK/wisp-icon-1024.png"

[ -f "$SRC" ] || { echo "icon source missing: $SRC" >&2; exit 1; }
command -v sips >/dev/null || { echo "sips missing (needs macOS)" >&2; exit 1; }
command -v iconutil >/dev/null || { echo "iconutil missing (needs macOS)" >&2; exit 1; }

mkdir -p "$WORK" "$(dirname "$OUT")"

case "$SRC" in
  *.svg)
    # sips cannot read SVG; render with whichever rasteriser exists.
    if command -v rsvg-convert >/dev/null; then
      rsvg-convert -w 1024 -h 1024 "$SRC" -o "$MASTER"
    elif python3 -c "import cairosvg" 2>/dev/null; then
      python3 -c "import cairosvg,sys; cairosvg.svg2png(url=sys.argv[1], write_to=sys.argv[2], output_width=1024, output_height=1024)" "$SRC" "$MASTER"
    elif command -v qlmanage >/dev/null; then
      qlmanage -t -s 1024 -o "$WORK" "$SRC" >/dev/null 2>&1
      mv "$WORK/$(basename "$SRC").png" "$MASTER"
    else
      echo "no SVG rasteriser: install cairosvg (pip) or rsvg-convert" >&2
      exit 1
    fi
    ;;
  *)
    sips -s format png "$SRC" --out "$MASTER" >/dev/null
    ;;
esac

# The master is always normalised to a 1024 square, the current spec.
sips -z 1024 1024 "$MASTER" --out "$MASTER" >/dev/null

iconset="$WORK/wisp.iconset"
rm -rf "$iconset"
mkdir -p "$iconset"
for size in 16 32 64 128 256 512; do
  sips -z "$size" "$size" "$MASTER" \
    --out "$iconset/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  sips -z "$double" "$double" "$MASTER" \
    --out "$iconset/icon_${size}x${size}@2x.png" >/dev/null
done

iconutil -c icns -o "$OUT" "$iconset"
[ -s "$OUT" ] || { echo "iconutil produced no icns" >&2; exit 1; }
echo "icon: $OUT"

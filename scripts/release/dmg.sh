#!/usr/bin/env bash
# macOS arm64 .dmg build (release tooling; docs/plans U3).
#
# Usage: scripts/release/dmg.sh build|verify|sha256
#
# Signing is automatic when a Developer ID identity is installed, and skipped
# otherwise so the release still produces a real (unsigned) .dmg. An unsigned
# DMG is never described as notarized: Gatekeeper asks the user to confirm.
#
#   IDENTITY=Developer ID Application   signing identity name
#   SIGN=1|0                            force signing on/off
set -euo pipefail

APP_DIR="${APP_DIR:-build/Wisp.app}"
DMG_NAME="${DMG_NAME:-Wisp-${RELEASE_TAG:-1.0.0}.dmg}"
IDENTITY="${IDENTITY:-Developer ID Application}"
SIGN="${SIGN:-auto}"

log() { printf '%s\n' "$*" >&2; }

has_signing() {
  command -v security >/dev/null || return 1
  security find-identity -v -p codesigning 2>/dev/null | grep -q "$IDENTITY"
}

signing_mode() {
  case "$SIGN" in
    1|true|yes) echo signed ;;
    0|false|no) echo unsigned ;;
    *) if has_signing; then echo signed; else echo unsigned; fi ;;
  esac
}

build() {
  [ -d "$APP_DIR" ] || { log "app missing: $APP_DIR"; exit 1; }
  command -v create-dmg >/dev/null || { log "create-dmg missing"; exit 1; }
  rm -f "$DMG_NAME"

  mode="$(signing_mode)"
  if [ "$mode" = signed ]; then
    command -v codesign >/dev/null || { log "codesign missing"; exit 1; }
    # Sign nested executables, libraries and plugins inside out. --deep is
    # never used to sign; it is verification-only.
    find "$APP_DIR" -type f -perm -u+x \
         -exec codesign -s "$IDENTITY" --options runtime --timestamp {} +
    codesign -s "$IDENTITY" --options runtime --timestamp --force "$APP_DIR"
    log "signed: $APP_DIR"
  else
    log "unsigned build: no '$IDENTITY' identity, Gatekeeper will ask"
  fi

  create-dmg \
    --volname "Wisp" \
    --icon "Wisp.app" 160 160 \
    --app-drop-link 480 160 \
    --no-internet-enable \
    "$DMG_NAME" "$APP_DIR" || {
      # Finder styling needs a GUI session; in CI (or a headless shell) build
      # the same DMG without the AppleScript layout pass.
      log "create-dmg layout pass failed; retrying without Finder styling"
      rm -f "$DMG_NAME"
      create-dmg --skip-jenkins --no-internet-enable \
        --app-drop-link 480 160 \
        "$DMG_NAME" "$APP_DIR"
    }

  [ -s "$DMG_NAME" ] || { log "create-dmg produced no $DMG_NAME"; exit 1; }

  if [ "$mode" = signed ]; then
    codesign -s "$IDENTITY" --options runtime --timestamp "$DMG_NAME"
    xcrun notarytool submit "$DMG_NAME" --wait
    xcrun stapler staple "$DMG_NAME"
    log "notarized and stapled: $DMG_NAME"
  fi
  sha256
}

verify() {
  [ -s "$DMG_NAME" ] || { log "dmg missing: $DMG_NAME"; exit 1; }
  hdiutil verify "$DMG_NAME" >/dev/null
  if [ "$(signing_mode)" = signed ]; then
    codesign --verify --deep --strict "$APP_DIR"
    xcrun stapler validate "$DMG_NAME"
  else
    log "unsigned dmg verified structurally only"
  fi
  log "dmg OK: $DMG_NAME"
}

sha256() {
  shasum -a 256 "$DMG_NAME"
}

case "${1:-}" in
  build) build ;;
  verify) verify ;;
  sha256) sha256 ;;
  *) log "usage: $0 {build|verify|sha256}"; exit 2 ;;
esac

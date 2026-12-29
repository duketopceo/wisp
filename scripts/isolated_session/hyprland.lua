-- Test-only Hyprland config for the isolated session
-- (scripts/isolated_session.py). It is deliberately bare: no Omarchy
-- defaults, no autostart, no bindings that reach the owner's tools.
-- Outputs are not declared here; `isolated_session.py start` creates the
-- two headless outputs through the instance socket and sets their modes.

-- no X11 clients: every sandbox app must speak Wayland natively, so
-- nothing can fall back to an X display on the owner's session
hl.config({
  xwayland = { enabled = false },
})

-- The nested session sees the owner's own keyboard as `wl_keyboard`. A Super
-- key held while it starts stays held in here, and then Enter reaches the
-- apps as Super+Enter. Wisp sends its keys through a virtual keyboard, so
-- the owner's keyboard is ignored.
hl.device({ name = "wl_keyboard", enabled = false })

#!/usr/bin/env bash
# job-watch's own browser: a real headed Chromium confined to Hyprland's
# phantom output HEADLESS-JW. Real browser => no headless-mode anti-bot
# tells; phantom output => it can never appear on a monitor or take focus.
# Install to ~/.local/share/job-watch/run-browser.sh and chmod +x.
set -u

# Wait for the compositor (user services can start before Hyprland).
for _ in $(seq 1 60); do
  hyprctl monitors >/dev/null 2>&1 && break
  sleep 1
done

# Create the phantom output if missing. It does not survive a compositor
# restart, but this script re-runs on every service restart, and the
# persistent workspace rule rebinds name:jobwatch to it automatically.
hyprctl monitors -j 2>/dev/null | grep -q '"HEADLESS-JW"' \
  || hyprctl output create headless HEADLESS-JW >/dev/null 2>&1 || true

exec /usr/lib/chromium/chromium \
  --ozone-platform=wayland \
  --ozone-platform-hint=wayland \
  --user-data-dir="$HOME/.local/share/job-watch/chromium-profile" \
  --class=chromium-jobwatch \
  --remote-debugging-port=9223 \
  --password-store=gnome-libsecret \
  --no-first-run \
  --no-default-browser-check \
  --disable-session-crashed-bubble \
  --hide-crash-restore-bubble \
  --disable-background-timer-throttling \
  --disable-backgrounding-occluded-windows \
  --disable-renderer-backgrounding \
  --mute-audio \
  https://mail.google.com/mail/u/0/

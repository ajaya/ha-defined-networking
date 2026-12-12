#!/usr/bin/env bash
# Render the README screenshots from docs/demo/demo.html (synthetic data only).
# Needs Google Chrome, plus pngquant and oxipng to shrink the PNGs.
# Usage: docs/demo/render.sh   (from the repository root or anywhere)
set -euo pipefail

cd "$(dirname "$0")/../.."
CHROME="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
PAGE="file://$PWD/docs/demo/demo.html"
OUT=docs/images

shot() { # name width height query
  "$CHROME" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=2 \
    --allow-file-access-from-files --virtual-time-budget=4000 \
    --window-size="$2,$3" --screenshot="$OUT/$1.png" "$PAGE?$4" 2>/dev/null
}

mkdir -p "$OUT"
shot network-view       1088 1110 "view=network"
shot network-view-dark  1088 1110 "view=network&theme=dark"
shot overview           1400 620  "view=overview"
shot action-required    1088 260  "view=attention"
shot stale-banner       1088 470  "view=table&network=net-lab&stale=rate"

for png in "$OUT"/*.png; do
  pngquant --force --skip-if-larger --quality=70-90 --output "$png" -- "$png" || true
  oxipng --quiet --opt 4 --strip safe "$png"
done
ls -lh "$OUT"

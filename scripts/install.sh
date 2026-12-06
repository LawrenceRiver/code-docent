#!/bin/bash
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
base="$HOME/Library/Application Support/TeachingLens"
app="$base/讲解放大镜.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
tmp=$(mktemp -d)
trap 'rm -r "$tmp"' EXIT
swiftc -suppress-warnings -swift-version 5 "$root/src/main.swift" "$root/src/Optics.swift" -o "$tmp/Lens"
pid=$(pgrep -fx "$app/Contents/MacOS/Lens" || true)
if [[ -n "$pid" ]]; then kill "$pid"; fi
cp "$tmp/Lens" "$app/Contents/MacOS/Lens"
cp "$root/src/Info.plist" "$app/Contents/"
cp "$root/src/"{main.swift,Optics.swift,lens_mcp.py,docent.py,source_walk.py,voice_service.py,voice_button.py} "$app/Contents/Resources/"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
codex mcp add teaching-lens -- /usr/bin/python3 -B "$root/src/lens_mcp.py"

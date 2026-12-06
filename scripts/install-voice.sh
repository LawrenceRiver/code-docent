#!/bin/bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
base="$HOME/Library/Application Support/TeachingLens/voice"
arch=$(uname -m)
[[ $arch == arm64 ]] || arch=x64
package="sherpa-onnx-v2.0.3-osx-$arch-shared"
mkdir -p "$base"
cd "$base"
stage=""
trap 'if [[ -n "$stage" ]]; then rm -rf "$stage"; fi' EXIT
for pair in "v2.0.3/$package" "tts-models/vits-melo-tts-zh_en" "tts-models/kokoro-int8-multi-lang-v1_1"; do
  name=${pair#*/}
  if [[ ! -d $name ]]; then
    stage=$(mktemp -d "$base/install.XXXXXX")
    curl -fLsS --retry 2 "https://github.com/k2-fsa/sherpa-onnx/releases/download/$pair.tar.bz2" -o "$stage/archive"
    if [[ $name == "$package" ]]; then
      hash=14afb4ed15dc4f376c69be5a795039824e47f5ffcfc2488556f796ecaf420d07
      if [[ $arch == x64 ]]; then hash=8fdd4f2c4dcda061437f68b292ebee9f3be1f3ab0f533cbbd20be9730dae68f0; fi
    elif [[ $name == kokoro-* ]]; then
      hash=259c9c8bc906d6078e4e0570421885dabb68b539c2f970fcbb890a58eeaf3e9c
    else
      hash=e58351ed7149f290a54534538badd4077cdbe6fddc964b24d0bee870415d1514
    fi
    echo "$hash  $stage/archive" | shasum -a 256 -c -
    tar -xjf "$stage/archive" -C "$stage"
    mv "$stage/$name" "$base/$name"
    rm -rf "$stage"
    stage=""
  fi
done
stage=$(mktemp -d "$base/install.XXXXXX")
echo '<?xml version="1.0"?><plist version="1.0"><dict><key>CFBundleIdentifier</key><string>local.codedocent.player</string><key>LSBackgroundOnly</key><true/></dict></plist>' > "$stage/info.plist"
swiftc "$root/src/VoicePlayer.swift" -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker "$stage/info.plist" -o "$stage/player"
mv "$stage/player" "$base/player"

#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
SDK=$(xcrun --sdk iphoneos --show-sdk-path)
BUILD_DIR="$PWD/build"
APP_DIR="$BUILD_DIR/Payload/C3Mirror.app"
OUT_IPA="$(cd .. && pwd)/dist/C3-Mirror-v0.4.1-unsigned.ipa"

rm -rf "$BUILD_DIR"
mkdir -p "$APP_DIR" ../dist

echo "Compiling arm64 iOS binary..."
xcrun --sdk iphoneos swiftc \
  -target arm64-apple-ios15.0 \
  -sdk "$SDK" \
  -O \
  -whole-module-optimization \
  -parse-as-library \
  -framework UIKit \
  -framework Foundation \
  -framework AVFoundation \
  -framework CoreMedia \
  -framework VideoToolbox \
  -framework WebKit \
  -framework Security \
  -framework CryptoKit \
  -o "$APP_DIR/C3Mirror" \
  StreamClient.swift AppDelegate.swift

cp Info.plist "$APP_DIR/Info.plist"
plutil -convert binary1 "$APP_DIR/Info.plist"

echo "Rendering iOS app icons..."
swift gen_icon.swift "$APP_DIR"

printf 'APPL????' > "$APP_DIR/PkgInfo"

echo "Packaging unsigned IPA..."
rm -f "$OUT_IPA"
(cd "$BUILD_DIR" && zip -qr "$OUT_IPA" Payload)
echo "Built: $OUT_IPA"
ls -lh "$OUT_IPA"

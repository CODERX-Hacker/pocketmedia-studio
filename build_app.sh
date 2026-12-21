#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_NAME="PocketMedia Studio"
BUNDLE_ID="com.pocketmedia.studio"
VERSION="2.3.0"
BUILD_NUMBER="9"
BUILD_DIR="$ROOT_DIR/build"
VENDOR_DIR="$BUILD_DIR/vendor/macos"
APP_BUNDLE="$BUILD_DIR/$APP_NAME.app"
CONTENTS_DIR="$APP_BUNDLE/Contents"
MACOS_DIR="$CONTENTS_DIR/MacOS"
HELPERS_DIR="$CONTENTS_DIR/Helpers"
RESOURCES_DIR="$CONTENTS_DIR/Resources"

cd "$ROOT_DIR"

# Fetch static macOS ffmpeg, ffprobe, and standalone yt-dlp if not cached locally
mkdir -p "$VENDOR_DIR"
if [ ! -x "$VENDOR_DIR/ffmpeg" ]; then
    echo "Fetching static macOS arm64 ffmpeg..."
    curl -fsSL "https://ffmpeg.martin-riedl.de/download/macos/arm64/1797088830_N-129895-g2e35c08f41/ffmpeg.zip" -o "$VENDOR_DIR/ffmpeg.zip"
    unzip -q -o "$VENDOR_DIR/ffmpeg.zip" -d "$VENDOR_DIR"
    rm -f "$VENDOR_DIR/ffmpeg.zip"
    chmod +x "$VENDOR_DIR/ffmpeg"
fi
if [ ! -x "$VENDOR_DIR/ffprobe" ]; then
    echo "Fetching static macOS arm64 ffprobe..."
    curl -fsSL "https://ffmpeg.martin-riedl.de/download/macos/arm64/1797088830_N-129895-g2e35c08f41/ffprobe.zip" -o "$VENDOR_DIR/ffprobe.zip"
    unzip -q -o "$VENDOR_DIR/ffprobe.zip" -d "$VENDOR_DIR"
    rm -f "$VENDOR_DIR/ffprobe.zip"
    chmod +x "$VENDOR_DIR/ffprobe"
fi
if [ ! -x "$VENDOR_DIR/yt-dlp" ]; then
    echo "Fetching standalone macOS yt-dlp..."
    curl -fsSL "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_macos" -o "$VENDOR_DIR/yt-dlp"
    chmod +x "$VENDOR_DIR/yt-dlp"
fi

swift build -c release

BIN_PATH="$(swift build -c release --show-bin-path)/YP3VideoConverter"

rm -rf "$APP_BUNDLE"
mkdir -p "$MACOS_DIR" "$HELPERS_DIR" "$RESOURCES_DIR"

cp "$BIN_PATH" "$MACOS_DIR/YP3VideoConverter"
chmod +x "$MACOS_DIR/YP3VideoConverter"

# Bundle standalone ffmpeg, ffprobe, and yt-dlp inside Contents/Helpers so zero terminal setup is needed
for tool in ffmpeg ffprobe yt-dlp; do
    if [ -x "$VENDOR_DIR/$tool" ]; then
        cp "$VENDOR_DIR/$tool" "$HELPERS_DIR/$tool"
        chmod +x "$HELPERS_DIR/$tool"
    fi
done

if [ -f "$ROOT_DIR/assets/AppIcon.icns" ]; then
    cp "$ROOT_DIR/assets/AppIcon.icns" "$RESOURCES_DIR/AppIcon.icns"
fi
if [ -f "$ROOT_DIR/assets/logo.png" ]; then
    cp "$ROOT_DIR/assets/logo.png" "$RESOURCES_DIR/logo.png"
fi
if [ -d "$ROOT_DIR/MP3-Name-Fixer" ]; then
    mkdir -p "$RESOURCES_DIR/MP3-Name-Fixer"
    cp "$ROOT_DIR/MP3-Name-Fixer/"*.py "$RESOURCES_DIR/MP3-Name-Fixer/"
    cp "$ROOT_DIR/MP3-Name-Fixer/README.md" "$RESOURCES_DIR/MP3-Name-Fixer/README.md"
fi

cat > "$CONTENTS_DIR/Info.plist" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>en</string>
    <key>CFBundleExecutable</key>
    <string>YP3VideoConverter</string>
    <key>CFBundleIdentifier</key>
    <string>${BUNDLE_ID}</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>${APP_NAME}</string>
    <key>CFBundleDisplayName</key>
    <string>${APP_NAME}</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>${VERSION}</string>
    <key>CFBundleVersion</key>
    <string>${BUILD_NUMBER}</string>
    <key>LSMinimumSystemVersion</key>
    <string>14.0</string>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>CFBundleDocumentTypes</key>
    <array>
        <dict>
            <key>CFBundleTypeName</key>
            <string>Video File</string>
            <key>CFBundleTypeRole</key>
            <string>Viewer</string>
            <key>LSItemContentTypes</key>
            <array>
                <string>public.movie</string>
                <string>public.video</string>
                <string>public.mpeg-4</string>
                <string>com.apple.quicktime-movie</string>
                <string>public.avi</string>
            </array>
        </dict>
    </array>
</dict>
</plist>
EOF

# Clear extended attributes and ad-hoc sign helper binaries and app bundle
xattr -cr "$APP_BUNDLE" >/dev/null 2>&1 || true
for tool in ffmpeg ffprobe yt-dlp; do
    if [ -f "$HELPERS_DIR/$tool" ]; then
        codesign --force --sign - "$HELPERS_DIR/$tool" >/dev/null 2>&1 || true
    fi
done
codesign --force --deep --sign - "$APP_BUNDLE" >/dev/null 2>&1 || true

# Build zip and .pkg installer
ditto -c -k --sequesterRsrc --keepParent "$APP_BUNDLE" "$BUILD_DIR/PocketMedia-Studio-macOS.app.zip"
rm -f "$BUILD_DIR/PocketMedia-Studio-macOS.pkg"
pkgbuild \
    --component "$APP_BUNDLE" \
    --install-location "/Applications" \
    --identifier "${BUNDLE_ID}" \
    --version "${VERSION}" \
    "$BUILD_DIR/PocketMedia-Studio-macOS.pkg" >/dev/null

echo "Built app: $APP_BUNDLE"
echo "Built zip: $BUILD_DIR/PocketMedia-Studio-macOS.app.zip"
echo "Built pkg: $BUILD_DIR/PocketMedia-Studio-macOS.pkg"

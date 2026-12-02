#!/bin/bash
# Makes Brecht.app in ~/Applications. Run again any time to rebuild it:
#   bash scripts/make_brecht_app.sh
# A real Mac app (brecht/mac/Brecht.swift): its own window, Dock icon and menus. When opened it starts Brecht on this
# Mac if it isn't running, and shows http://127.0.0.1:8770 inside it. Needs Xcode's command-line tools.
set -e
SRC="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$SRC"
APP="$HOME/Applications/Brecht.app"
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
TMP="$(mktemp -d)"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Brecht</string>
  <key>CFBundleDisplayName</key><string>Brecht</string>
  <key>CFBundleIdentifier</key><string>com.bluesheepfilms.brecht</string>
  <key>CFBundleVersion</key><string>2</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleExecutable</key><string>Brecht</string>
  <key>CFBundleIconFile</key><string>Brecht</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSHumanReadableCopyright</key><string>Blue Sheep Films.</string>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
  <key>CFBundleURLTypes</key><array><dict><key>CFBundleURLName</key><string>Brecht script</string>
    <key>CFBundleURLSchemes</key><array><string>brecht</string></array></dict></array>
</dict></plist>
EOF

# The app itself: a native Mac window around the Brecht page (brecht/mac/Brecht.swift).
sed -e "s|REPO_PATH|$REPO|" -e "s|UV_PATH|$UV|" "$SRC/brecht/mac/Brecht.swift" > "$TMP/Brecht.swift"
swiftc -O -o "$APP/Contents/MacOS/Brecht" "$TMP/Brecht.swift" -framework Cocoa -framework WebKit

# The icon: a white B in Courier Prime Bold on Blue Sheep cobalt, rounded like a Mac icon.
"$UV" run --project "$REPO" --with pillow python - "$TMP" "$SRC" <<'PY'
import sys
from PIL import Image, ImageDraw, ImageFont
out, repo = sys.argv[1], sys.argv[2]
S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([80, 80, S - 80, S - 80], radius=190, fill=(21, 53, 232, 255))
font = ImageFont.truetype(f"{repo}/brecht/fonts/CourierPrimeBold.ttf", 640)
box = d.textbbox((0, 0), "B", font=font)
d.text(((S - (box[2] - box[0])) / 2 - box[0], (S - (box[3] - box[1])) / 2 - box[1] - 10), "B", font=font, fill=(247, 246, 242, 255))
img.save(f"{out}/icon.png")
PY
mkdir -p "$TMP/Brecht.iconset"
for s in 16 32 128 256 512; do
  sips -z $s $s "$TMP/icon.png" --out "$TMP/Brecht.iconset/icon_${s}x${s}.png" >/dev/null
  sips -z $((s * 2)) $((s * 2)) "$TMP/icon.png" --out "$TMP/Brecht.iconset/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$TMP/Brecht.iconset" -o "$APP/Contents/Resources/Brecht.icns"
codesign --force --sign - "$APP" >/dev/null 2>&1 || true
touch "$APP"
rm -rf "$TMP"
echo "Made $APP"

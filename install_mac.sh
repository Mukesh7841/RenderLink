#!/bin/bash
# RenderLink - Mac installer. Double-click "Install RenderLink.command" or run:  bash install_mac.sh
# Installs into ~/Library/Application Support/RenderLink/app and creates ~/Applications/RenderLink.app.
# Later versions arrive automatically from GitHub Releases (see renderlink/updater.py).
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/Library/Application Support/RenderLink/app"
echo "== RenderLink Mac setup =="

if ! command -v brew >/dev/null; then
  echo "Homebrew is required: https://brew.sh  (install it, then run this again)"; exit 1
fi
for pkg in syncthing ffmpeg; do
  command -v $pkg >/dev/null || { echo "Installing $pkg"; HOMEBREW_NO_AUTO_UPDATE=1 brew install $pkg; }
done
PY=$(command -v python3)
[ -n "$PY" ] || { echo "Installing Python"; HOMEBREW_NO_AUTO_UPDATE=1 brew install python; PY=$(command -v python3); }

# stop a running copy so its files can be replaced
curl -s -m 3 -X POST http://127.0.0.1:47821/api/quit -d '{}' >/dev/null 2>&1 && sleep 3 || true

mkdir -p "$DEST"
rm -rf "$DEST/renderlink" "$DEST/update/staged"
rsync -a --exclude "__pycache__" --exclude "._*" --exclude ".DS_Store" "$SRC/renderlink" "$DEST/"
cp "$SRC/launch.py" "$SRC/requirements.txt" "$DEST/"
[ -d "$DEST/.venv" ] || "$PY" -m venv "$DEST/.venv"
"$DEST/.venv/bin/python" -m pip install -q --upgrade pip
"$DEST/.venv/bin/python" -m pip install -q -r "$DEST/requirements.txt"

[ -x /Applications/Blender.app/Contents/MacOS/Blender ] || echo "Note: /Applications/Blender.app not found. Set the Blender path in Settings."

APP="$HOME/Applications/RenderLink.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cat > "$APP/Contents/MacOS/RenderLink" <<EOF
#!/bin/bash
cd "$DEST"
exec "$DEST/.venv/bin/python" "$DEST/launch.py" mac
EOF
chmod +x "$APP/Contents/MacOS/RenderLink"
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>RenderLink</string>
<key>CFBundleDisplayName</key><string>RenderLink</string>
<key>CFBundleIdentifier</key><string>com.renderlink.mac</string>
<key>CFBundleExecutable</key><string>RenderLink</string>
<key>CFBundleIconFile</key><string>icon</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>LSMinimumSystemVersion</key><string>12.0</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF
[ -f "$SRC/assets/icon.icns" ] && cp "$SRC/assets/icon.icns" "$APP/Contents/Resources/icon.icns"
echo
echo "Done. App: $APP"
echo "Open it from Spotlight (RenderLink). Updates install automatically."
open "$APP" || true

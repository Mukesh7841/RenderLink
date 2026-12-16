#!/bin/bash
# RenderLink - one-step Mac setup. Nothing else to install first (no Homebrew, no Python).
#   curl -fsSL https://raw.githubusercontent.com/Mukesh7841/RenderLink/main/install.sh | bash           (main Mac)
#   curl -fsSL https://raw.githubusercontent.com/Mukesh7841/RenderLink/main/install.sh | bash -s node   (extra Mac that renders)
# Run again any time to repair. Settings and renders in ~/RenderLink are kept.
set -euo pipefail
REPO="Mukesh7841/RenderLink"
PY_URL_BASE="https://github.com/astral-sh/python-build-standalone/releases/download/20261215"
PY_VER="3.12.16+20261215"
DEST="$HOME/Library/Application Support/RenderLink/app"
DATA="$HOME/RenderLink"
BIN="$DATA/bin"
case "${1:-mac}" in
  node|worker) ROLE=worker; APPNAME="RenderLink Node"; BUNDLE=com.renderlink.node; PORT=47822 ;;
  *)           ROLE=mac;    APPNAME="RenderLink";      BUNDLE=com.renderlink.mac;  PORT=47821 ;;
esac
APP="$HOME/Applications/$APPNAME.app"
SRC=""; [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ] && SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

step() { printf "\n\033[1;36m==\033[0m %s\n" "$1"; }
fetch() { curl -fL --retry 3 --progress-bar -o "$2" "$1"; }
case "$(uname -m)" in arm64) ARCH=arm64; PYA=aarch64; FFA=arm64 ;; *) ARCH=amd64; PYA=x86_64; FFA=x64 ;; esac

printf "\033[1m%s setup\033[0m  (takes 1-3 minutes)\n" "$APPNAME"
# one Mac is either the main Mac or a render node, never both (they share ~/RenderLink)
OLDROLE=$(sed -n 's/.*"role": *"\([a-z]*\)".*/\1/p' "$DATA/config.json" 2>/dev/null | head -1 || true)
if [ -n "$OLDROLE" ] && [ "$OLDROLE" != "$ROLE" ]; then
  if [ "$OLDROLE" = mac ]; then echo "This Mac is already your main RenderLink Mac. A render node goes on a different Mac."
  else echo "This Mac is already set up as a render node. To make it the main Mac, delete $DATA/config.json first."; fi
  exit 1
fi
mkdir -p "$DEST" "$BIN"

# stop a running copy so its files can be replaced
curl -s -m 3 -X POST "http://127.0.0.1:$PORT/api/quit" -d '{}' >/dev/null 2>&1 && sleep 3 || true
pkill -f "launch.py $ROLE" 2>/dev/null || true; pkill -f "renderlink $ROLE" 2>/dev/null || true; sleep 1

step "App"
if [ -n "$SRC" ] && [ -f "$SRC/renderlink/__init__.py" ]; then
  PKG="$SRC"                                  # run from an unzipped copy / developer folder
else
  URL=$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" | grep -o '"browser_download_url": *"[^"]*renderlink-app-[^"]*\.zip"' | head -1 | sed 's/.*"\(https[^"]*\)"/\1/')
  [ -n "$URL" ] || { echo "Could not find the latest RenderLink release."; exit 1; }
  fetch "$URL" "$TMP/app.zip"
  mkdir -p "$TMP/app" && unzip -q "$TMP/app.zip" -d "$TMP/app"
  PKG="$TMP/app"
fi
rm -rf "$DEST/renderlink" "$DEST/update/staged" "$DEST/.venv"
rsync -a --exclude "__pycache__" --exclude "._*" --exclude ".DS_Store" "$PKG/renderlink" "$DEST/"
cp "$PKG/launch.py" "$PKG/requirements.txt" "$DEST/"
echo "Installed $(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$DEST/renderlink/__init__.py")"

step "Python (private copy, only for RenderLink)"
PY="$DEST/python/bin/python3"
if ! "$PY" -c "import sys; assert sys.version_info[:2] == (3, 12)" 2>/dev/null; then
  fetch "$PY_URL_BASE/cpython-$PY_VER-$PYA-apple-darwin-install_only.tar.gz" "$TMP/py.tgz"
  rm -rf "$DEST/python" && tar -xzf "$TMP/py.tgz" -C "$DEST"
fi
"$PY" -m pip install -q --disable-pip-version-check -r "$DEST/requirements.txt"
mkdir -p "$DEST/update" && shasum "$DEST/requirements.txt" | awk '{print $1}' > "$DEST/update/requirements.sha1"

step "Syncthing (moves files between the computers)"
if [ ! -x "$BIN/syncthing" ]; then
  URL=$(curl -fsSL https://api.github.com/repos/syncthing/syncthing/releases/latest | grep -o "\"browser_download_url\": *\"[^\"]*syncthing-macos-$ARCH-[^\"]*\.zip\"" | head -1 | sed 's/.*"\(https[^"]*\)"/\1/')
  fetch "$URL" "$TMP/st.zip" && unzip -q "$TMP/st.zip" -d "$TMP/st"
  cp "$(find "$TMP/st" -name syncthing -type f | head -1)" "$BIN/syncthing" && chmod +x "$BIN/syncthing"
fi

step "ffmpeg (makes the MP4)"
if [ "$ROLE" = mac ] && [ ! -x "$BIN/ffmpeg" ] && ! command -v ffmpeg >/dev/null; then
  fetch "https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/ffmpeg-darwin-$FFA.gz" "$TMP/ff.gz"
  gunzip -c "$TMP/ff.gz" > "$BIN/ffmpeg" && chmod +x "$BIN/ffmpeg"
fi

step "Mac app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cat > "$APP/Contents/MacOS/RenderLink" <<EOF
#!/bin/bash
cd "$DEST"
exec "$PY" "$DEST/launch.py" $ROLE
EOF
chmod +x "$APP/Contents/MacOS/RenderLink"
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>$APPNAME</string>
<key>CFBundleDisplayName</key><string>$APPNAME</string>
<key>CFBundleIdentifier</key><string>$BUNDLE</string>
<key>CFBundleExecutable</key><string>RenderLink</string>
<key>CFBundleIconFile</key><string>icon</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>LSMinimumSystemVersion</key><string>12.0</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF
[ -f "$DEST/renderlink/ui/icon.icns" ] && cp "$DEST/renderlink/ui/icon.icns" "$APP/Contents/Resources/icon.icns"
[ -x /Applications/Blender.app/Contents/MacOS/Blender ] || echo "Note: Blender is not in Applications. Pick it later in Settings."

printf "\n\033[1;32mDone.\033[0m %s is opening. Next time open it from Spotlight. Updates install by themselves.\n" "$APPNAME"
[ "$ROLE" = worker ] && printf "Paste the connect code from the main Mac into the window that opens.\n"
open "$APP" || true

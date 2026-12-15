#!/bin/bash
# Publish a new RenderLink version. Every installed copy (Mac and render PCs) picks it up automatically.
#   ./release.sh 1.0.1 "What changed"
#   ./release.sh --build-only          (just make the zips in dist/, no GitHub)
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
BUILD_ONLY=0
if [ "$1" = "--build-only" ]; then BUILD_ONLY=1; VER=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' renderlink/__init__.py); else VER="$1"; NOTES="${2:-RenderLink $1}"; fi
[ -n "$VER" ] || { echo "usage: ./release.sh X.Y.Z \"notes\""; exit 1; }

if [ $BUILD_ONLY = 0 ]; then
  REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)
  git diff --quiet HEAD -- . ':!renderlink/__init__.py' ':!renderlink/update.json' || { echo "Commit your changes first."; exit 1; }
  printf '__version__ = "%s"\n' "$VER" > renderlink/__init__.py
  printf '{"repo": "%s"}\n' "$REPO" > renderlink/update.json
fi

OUT="$ROOT/dist"; rm -rf "$OUT"; mkdir -p "$OUT/stage"
copy_app() {   # $1 = destination folder
  mkdir -p "$1"
  rsync -a --exclude "__pycache__" --exclude "._*" --exclude ".DS_Store" renderlink "$1/"
  cp launch.py requirements.txt "$1/"
}
# 1) the update package every installed copy downloads
copy_app "$OUT/stage/app"
(cd "$OUT/stage/app" && COPYFILE_DISABLE=1 zip -qr -X "$OUT/renderlink-app-$VER.zip" . -x "*/._*" "*/.DS_Store")
(cd "$OUT" && shasum -a 256 "renderlink-app-$VER.zip" | awk '{print $1}' > "renderlink-app-$VER.zip.sha256")
# 2) Windows installer for the render PC
W="$OUT/stage/RenderLink-Windows"; copy_app "$W"
for f in "Install RenderLink.bat" install_windows.ps1 "READ ME FIRST.txt"; do perl -pe 's/\r?\n/\r\n/' "windows/$f" > "$W/$f"; done
(cd "$OUT/stage" && COPYFILE_DISABLE=1 zip -qr -X "$OUT/RenderLink-Windows.zip" RenderLink-Windows -x "*/._*")
# 3) Mac installer
M="$OUT/stage/RenderLink-Mac"; copy_app "$M"; mkdir -p "$M/assets"
cp install_mac.sh "Install RenderLink.command" "$M/"; cp assets/icon.icns "$M/assets/"
(cd "$OUT/stage" && COPYFILE_DISABLE=1 zip -qry -X "$OUT/RenderLink-Mac.zip" RenderLink-Mac -x "*/._*")
rm -rf "$OUT/stage"
ls -la "$OUT"

[ $BUILD_ONLY = 1 ] && exit 0
git add renderlink/__init__.py renderlink/update.json
git commit -qm "Release $VER" || true
git tag -a "v$VER" -m "RenderLink $VER"
git push -q origin HEAD --tags
gh release create "v$VER" --title "RenderLink $VER" --notes "$NOTES" \
  "$OUT/renderlink-app-$VER.zip" "$OUT/renderlink-app-$VER.zip.sha256" "$OUT/RenderLink-Windows.zip" "$OUT/RenderLink-Mac.zip"
echo "Released v$VER. Installed copies update within ~30 minutes (or on next start)."

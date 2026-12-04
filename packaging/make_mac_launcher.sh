#!/bin/sh
# macOS: builds Ukiyomi.app, which starts Ukiyomi from this folder (its .venv), to open from Launchpad,
# Spotlight or the Dock instead of the Terminal. It holds no copy of Ukiyomi, only a small program
# (packaging/mac_launcher.c) that runs the .venv's Python inside the app: macOS then asks the Screen Recording
# permission for "Ukiyomi" alone, not for Python.
#
#   sh packaging/make_mac_launcher.sh [DESTINATION]      (default: ~/Applications)
#
# Rebuild it if the project folder moves or the .venv gets another Python version. Needs Apple's command line
# tools (clang): xcode-select --install
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DEST=${1:-"$HOME/Applications"}
APP="$DEST/Ukiyomi.app"
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || { echo "No $PY: create the .venv first (see CONTRIBUTING.md)." >&2; exit 1; }
command -v clang >/dev/null || { echo "No clang: install Apple's command line tools (xcode-select --install)." >&2; exit 1; }
VERSION=$(sed -n 's/^version = "\(.*\)"/\1/p' "$ROOT/pyproject.toml")

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

# the program: compiled against the .venv's Python (one compiler argument per line, spaces kept)
"$PY" - > "$WORK/flags" <<'EOF'
import sysconfig
v = sysconfig.get_config_var
print("-I" + v("INCLUDEPY"))
if v("PYTHONFRAMEWORK"):                     # Homebrew, python.org: Python.framework
    print("-F" + v("PYTHONFRAMEWORKPREFIX"))
    print("-framework")
    print(v("PYTHONFRAMEWORK"))
else:                                        # pyenv and other builds: libpythonX.Y.dylib
    print("-L" + v("LIBDIR"))
    print("-lpython" + v("LDVERSION"))
    print("-Wl,-rpath," + v("LIBDIR"))
EOF
OLD_IFS=$IFS
IFS='
'
set -- $(cat "$WORK/flags")
IFS=$OLD_IFS
clang -O2 -Wall -mmacosx-version-min=13.0 -o "$WORK/Ukiyomi" "$ROOT/packaging/mac_launcher.c" "$@"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
mv "$WORK/Ukiyomi" "$APP/Contents/MacOS/Ukiyomi"
printf '%s\n' "$ROOT" > "$APP/Contents/Resources/project_folder.txt"

# LSUIElement: no Dock icon while it runs, Ukiyomi lives in the menu bar
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Ukiyomi</string>
  <key>CFBundleDisplayName</key><string>Ukiyomi</string>
  <key>CFBundleIdentifier</key><string>local.ukiyomi.launcher</string>
  <key>CFBundleExecutable</key><string>Ukiyomi</string>
  <key>CFBundleIconFile</key><string>Ukiyomi</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
EOF
plutil -lint "$APP/Contents/Info.plist" >/dev/null

# icon: the lantern of assets/ukiyomi_512.png at every size macOS asks for
ICONSET="$WORK/Ukiyomi.iconset"
mkdir -p "$ICONSET"
for s in 16 32 128 256; do
  sips -z $s $s "$ROOT/assets/ukiyomi_512.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  d=$((s * 2))
  sips -z $d $d "$ROOT/assets/ukiyomi_512.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
cp "$ROOT/assets/ukiyomi_512.png" "$ICONSET/icon_512x512.png"
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/Ukiyomi.icns"

# one signature for the whole app (Apple silicon runs only signed programs; "-" = signed on this Mac)
codesign --force --sign - "$APP" >/dev/null 2>&1 || true
touch "$APP"   # Finder and Launchpad see the new icon
echo "$APP"

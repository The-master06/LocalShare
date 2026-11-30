#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIST="$ROOT/dist"
WORKDIR="$(mktemp -d)"
VERSION="${LOCALSHARE_VERSION:-1.0.0}"
PACKAGE_ROOT="$WORKDIR/localshare_${VERSION}_amd64"
OUTPUT="$DIST/localshare_${VERSION}_amd64.deb"
trap 'rm -rf "$WORKDIR"' EXIT

if [[ ! "$VERSION" =~ ^[0-9]+(\.[0-9]+){1,3}$ ]]; then
  echo "Invalid Debian package version: $VERSION" >&2
  exit 1
fi

if [[ ! -f "$DIST/LocalShare" ]]; then
  echo "Missing Linux executable: $DIST/LocalShare" >&2
  exit 1
fi

if ! command -v dpkg-deb >/dev/null 2>&1; then
  echo "dpkg-deb is required to build the Debian package" >&2
  exit 1
fi

mkdir -p \
  "$PACKAGE_ROOT/DEBIAN" \
  "$PACKAGE_ROOT/usr/lib/localshare" \
  "$PACKAGE_ROOT/usr/bin" \
  "$PACKAGE_ROOT/usr/share/applications" \
  "$PACKAGE_ROOT/usr/share/icons/hicolor/256x256/apps" \
  "$DIST"

install -m 755 "$DIST/LocalShare" "$PACKAGE_ROOT/usr/lib/localshare/LocalShare"
install -m 644 "$ROOT/localshare_assets/localshare.png" \
  "$PACKAGE_ROOT/usr/share/icons/hicolor/256x256/apps/localshare.png"

cat > "$PACKAGE_ROOT/usr/bin/localshare" <<'EOF'
#!/bin/sh
exec /usr/lib/localshare/LocalShare "$@"
EOF
chmod 755 "$PACKAGE_ROOT/usr/bin/localshare"

cat > "$PACKAGE_ROOT/usr/share/applications/localshare.desktop" <<'EOF'
[Desktop Entry]
Name=LocalShare
Comment=Share files with devices on your local network
Exec=localshare
Icon=localshare
Type=Application
Categories=Utility;Network;
Terminal=false
EOF

cat > "$PACKAGE_ROOT/DEBIAN/control" <<EOF
Package: localshare
Version: $VERSION
Section: net
Priority: optional
Architecture: amd64
Depends: libgtk-3-0, libwebkit2gtk-4.1-0
Maintainer: LocalShare maintainers <noreply@localshare.invalid>
Description: Local network file sharing
 Share files with nearby devices through a web browser.
EOF

dpkg-deb --build --root-owner-group "$PACKAGE_ROOT" "$OUTPUT"
echo "Created $OUTPUT"

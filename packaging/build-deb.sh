#!/usr/bin/env bash
set -e
PKG_DIR="build/dolphin-nas_1.3.0_amd64"
mkdir -p "$PKG_DIR/DEBIAN" "$PKG_DIR/opt/dolphin-nas" "$PKG_DIR/usr/bin" dist
cp -r dist/DolphinNAS/* "$PKG_DIR/opt/dolphin-nas/"
ln -sf /opt/dolphin-nas/DolphinNAS "$PKG_DIR/usr/bin/dolphin-nas"

cat << 'EOF' > "$PKG_DIR/DEBIAN/control"
Package: dolphin-nas
Version: 1.3.0
Section: net
Priority: optional
Architecture: amd64
Maintainer: SecureCurtain
Description: Cross-platform HTTPS self-hosted NAS with KDE Dolphin UI
EOF

dpkg-deb --build "$PKG_DIR" "dist/dolphin-nas_1.3.0_amd64.deb"

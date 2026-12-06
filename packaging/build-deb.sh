#!/usr/bin/env bash
set -e
VER="${APP_VERSION:-1.6.0}"
PKG_DIR="build/dolphin-nas_${VER}_amd64"
mkdir -p "$PKG_DIR/DEBIAN" "$PKG_DIR/opt/dolphin-nas" "$PKG_DIR/usr/bin" dist
cp -r dist/DolphinNAS/* "$PKG_DIR/opt/dolphin-nas/"
ln -sf /opt/dolphin-nas/DolphinNAS "$PKG_DIR/usr/bin/dolphin-nas"

cat << EOF > "$PKG_DIR/DEBIAN/control"
Package: dolphin-nas
Version: ${VER}
Section: net
Priority: optional
Architecture: amd64
Depends: libc6, avahi-daemon, libnss-mdns
Maintainer: SecureCurtain
Description: Cross-platform HTTPS self-hosted NAS with KDE Dolphin UI
EOF

cat << 'EOF' > "$PKG_DIR/DEBIAN/postinst"
#!/usr/bin/env bash
set -e
mkdir -p /etc/systemd/system/avahi-daemon.service.d
cat << 'INNER_EOF' > /etc/systemd/system/avahi-daemon.service.d/restart.conf
[Service]
Restart=always
RestartSec=2
INNER_EOF
systemctl daemon-reload >/dev/null 2>&1 || true
systemctl enable --now avahi-daemon >/dev/null 2>&1 || true
/usr/bin/dolphin-nas --trust-cert --apply-firewall --no-browser >/dev/null 2>&1 || true
echo "Licensing: Free for personal/open-source use (GPLv3). Commercial/White-Label License (\$79): https://curtainbug.gumroad.com/l/mebmvx"
EOF
chmod 0755 "$PKG_DIR/DEBIAN/postinst"

dpkg-deb --build "$PKG_DIR" "dist/dolphin-nas_${VER}_amd64.deb"

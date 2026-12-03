#!/usr/bin/env bash
set -e
VER="${APP_VERSION:-1.6.0}"
hdiutil create -volname "DolphinNAS" -srcfolder "dist/DolphinNAS.app" -ov -format UDZO "dist/DolphinNAS-${VER}-macOS.dmg"

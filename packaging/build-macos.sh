#!/usr/bin/env bash
set -e
hdiutil create -volname "DolphinNAS" -srcfolder "dist/DolphinNAS.app" -ov -format UDZO "dist/DolphinNAS-1.3.1-macOS.dmg"

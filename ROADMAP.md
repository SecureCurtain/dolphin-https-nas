# Dolphin HTTPS NAS — 5-Phase Master Roadmap

- [x] **Phase 1 (`v1.4.0`) — File & Keyboard Power Pack**
  - [x] Part 1A: Recursive subfolder search, Archive extract & compress (`.zip`, `.tar.gz`), Nested folder uploads
  - [x] Part 1B: Multi-select checkboxes & batch move/trash/zip, Desktop Dolphin hotkeys (`Ctrl+C/X/V`, `F2`, `Delete`)
- [x] **Phase 2 (`v1.5.0`) — Media, Docs & Verification**
  - [x] In-browser PDF & Markdown viewer, Cached thumbnail grid, Continuous audio playlist queue, One-click SHA-256 / MD5 checksum verifier
- [x] **Phase 3 (`v1.6.0`) — Native OS & Mobile Mounting**
  - [x] Built-in HTTPS WebDAV endpoint (mount as `Z:\` in Windows, Dolphin network drive on Arch, macOS Finder), PWA mobile home-screen support
- [x] **Phase 4 (`v1.7.0`) — Automated Backups & Versioning**
  - [x] Scheduled folder-to-folder mirror/backup jobs across drives, Automatic file versioning / rollback snapshots
- [ ] **Phase 5 (`v2.0.0`) — Multi-User, 2FA, Zero-Config `.local` & Telemetry**
  - [ ] Part 5A: Automatic IP-change TLS renewal + `<hostname>.local` mDNS support (zero router setup needed) + Live hardware telemetry dashboard (CPU, RAM, disk, LAN IPs & `.local` address)
  - [ ] Part 5B: Persistent share links + Upload-Only Drop-Boxes + Active session manager (view & revoke logged-in devices)
  - [ ] Part 5C: Multi-user accounts & per-share RBAC (`Read-Only` / `Read-Write` / `No Access`) + TOTP Two-Factor Authentication (2FA)

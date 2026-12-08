# Dolphin HTTPS NAS — Product & Engineering Roadmap

## Completed Milestones (`v1.0.0` – `v2.4.0`)

- [x] **Phase 1 (`v1.0.0` – `v1.5.0`) — Core Dolphin File Manager & HTTPS Foundation**
  - [x] KDE Dolphin-inspired dark UI, breadcrumb navigation, dual-pane split view (`F3`), and keyboard shortcuts
  - [x] Wildcard subfolder search, batch ZIP download, batch delete, and Trash & Restore
  - [x] Zero-CDN local static assets and local TLS encryption

- [x] **Phase 2 (`v1.6.0` – `v1.9.0`) — Native WebDAV, TOTP 2FA, Backups & Cross-Platform Installers**
  - [x] Native WebDAV endpoint (`/webdav/`) with HTTP Basic Auth over HTTPS and `LOCK`/`UNLOCK` support
  - [x] Authenticator-app TOTP 2FA (`Google Authenticator` / `Aegis` / `KeePassXC`) and Argon2id password hashing
  - [x] Scheduled folder-to-folder mirror backup jobs
  - [x] Automated GitHub Actions release builds for Windows (`.exe`), Arch Linux (`.pkg.tar.zst`), Debian/Ubuntu (`.deb`), and macOS (`.dmg`)

- [x] **Phase 3 (`v2.0.0`) — Media Streaming, Versioning, Drop-Boxes & Device Sessions**
  - [x] Built-in HTML5 video player, folder audio playlist queue, PDF viewer, and Markdown renderer
  - [x] SHA-256 checksum verification and automatic 5-snapshot file version history
  - [x] Expiring PIN-protected file download links (`/s/...`) and upload-only client Drop-Boxes (`/drop/...`)
  - [x] Active device session tracking/revocation and Progressive Web App (PWA) install support

- [x] **Phase 4 & 5 (`v2.1.0`) — Per-User Sandboxed Home Vaults & Commercial Manual**
  - [x] Strict per-user `.dolphin_users/<username>/` path jails across both web UI and WebDAV (`My Private Files`)
  - [x] Per-share read/write RBAC enforcement and "Private Sandbox Only" user creation
  - [x] Complete `ADMIN_AND_USER_MANUAL.md` attached to every GitHub Release

- [x] **Phase 6 & 7 (`v2.2.0` – `v2.3.7`) — Zero-Friction Onboarding, 2-Tier Local PKI & Multi-NAS Mappers**
  - [x] Industry-standard 2-Tier Local PKI (`rootCA.pem` + `cert.pem`) with fast ECDSA P-256 keys and unique Root CA IDs
  - [x] Automatic mDNS (`UDP 5353`), `avahi-daemon` `Restart=always` hardening, and `loginctl enable-linger` boot persistence
  - [x] Auto-browser launch on startup, pre-filled `~/DolphinNAS` first-time setup path, global crash guard, and OS sleep/hibernation blocker (`SetThreadExecutionState`, `systemd-inhibit`, `caffeinate`)
  - [x] Self-service **Change My Password** endpoint (`/api/auth/change-password`) and form inside **Users & 2FA**
  - [x] One-click **Windows (`Rclone + WinFsp` auto-free drive letter)**, **Linux (`.sh`)**, and **macOS (`.command`)** multi-NAS drive mappers
  - [x] Responsive window scaling for half-screen and narrow browser windows

- [x] **Phase 8 (`v2.4.0`) — Licensing Notices, Custom NAS Discovery, Storage Pool, Multi-Mode Sync & White-Labeling**
  - [x] **GPLv3 vs. Commercial License Notice (`$79` Gumroad Hotlink):** Displayed in Windows graphical installer (`InfoBeforeFile`), Linux `.deb`/`.pkg.tar.zst` post-install, macOS `.dmg`, and First-Time Setup / System modals
  - [x] **Custom NAS Designation & Zeroconf Broadcast (`--name` CLI & Setup Option):** Advertises `<name>.local` aliases and `_https._tcp` / `_webdavs._tcp` discovery records without renaming the host OS
  - [x] **Storage Pool & Drive Availability Manager:** Toggle configured drives **Online / Offline (Maintenance Mode)** without removing user permissions, auto-detect newly attached hardware drives/volumes, migrate sandboxed user vaults across drives, and monitor live disk usage bars with **90%-full capacity warning**
  - [x] **Flexible Multi-Mode Mirroring & Sync Rules:** Support **One-Way Additive Copy**, **Exact One-Way Mirror** (syncs deletions), and **Two-Way Bi-Directional Sync** (newest file wins) with wildcard exclusion patterns (`*.tmp`, etc.) and per-job last-run status logs
  - [x] **System Maintenance & Disaster Recovery:** One-click **"Empty All Trash Bins"**, **"Prune Old File Versions"**, and **Export / Restore NAS Configuration (`.zip`)** (`data/` and `certs/`)
  - [x] **Commercial White-Label Branding:** Upload custom company logo, set custom NAS title, and customize client Drop-Box header directly in the Admin UI

---

## Upcoming Commercial & Feature Phases

- [ ] **Phase 8.1 (`v2.4.1`) — Advanced Quotas & Security Audit Polish**
  - [ ] Per-user gigabyte storage quotas for sandboxed user vaults
  - [ ] Manual TLS leaf certificate rotation button, downloadable `audit.log` report, and configurable session timeout / lockout thresholds

- [ ] **Phase 9 (`v2.5.0`) — Off-Site Encrypted Sync & Secure Mobile Camera Roll Ingestion**
    - [ ] **Clean CLI Setup Exit & Stale-Port Reclaim:** Exit immediately after `--install-service` / `--apply-firewall` / `--trust-cert` administrative commands instead of launching a duplicate Uvicorn process, and automatically reclaim stale port `8443` listeners on startup

  - [ ] Optional encrypted off-site backup target (Backblaze B2 / S3 / SFTP via Rclone) for 3-2-1 disaster recovery
  - [ ] **Isolated Mobile Vault & AV Scan Gate (`Mobile_Uploads/`):** Route all files originating from or modified by iOS/Android devices into an isolated `Mobile_Uploads/` sandbox subfolder and run automated host AV scans (`ClamAV` on Linux/macOS, `Windows Defender MpCmdRun` on Windows, plus built-in magic-byte/polyglot verification) with automatic quarantine on threat detection
  - [ ] **Mobile Sync Clients:** One-tap PWA Camera Roll uploader + iOS Shortcuts automation & lightweight Android/iOS companion sync helper
  - [ ] include a script to install a cron job to auto-start all services in case of reboot. Ex: power outage, locked computer...
- [ ] Design a SecureCurtain Website that has package and payment options. This must include different pages that cover ALL aspects of each app. Each page has a highlevel description of each function with hotlinks to other pages that go more in depth about that part of the app or that part of the function.
- [ ] **Phase 10 (`v2.6.0`) — Thick Client Desktop Agent (Folder Redirection)**
  - [ ] Cross-platform desktop background agent (Windows, Linux, macOS) to transparently redirect user folders (`Desktop`, `Documents`, `Pictures`, `Downloads`) and application data profiles onto Dolphin NAS shares
 - [ ] Built in WATCHDOG to make sure services are running and stay running and an in depth logger that records all service crashes and restarts, with all login attempts, both successful and failed. 
 - [ ] Browser extension that auto-reconnects after the server restarts.
---

## Go-To-Market & $0-Capital Launch Checklist

- [x] Publish `COMMERCIAL_LICENSE.txt` and `ADMIN_AND_USER_MANUAL.md` on Gumroad ($0 upfront)
- [x] Add Commercial Licensing & Remote Setup pricing section to `README.md`
- [ ] Post local setup service ad on **KSL Classifieds** (Northern Utah — Computer / Tech Services)
- [ ] Post local setup service ad on **Facebook Marketplace** (Box Elder & Cache Valley)
- [ ] Publish freelance deployment gig on **Fiverr / Upwork**

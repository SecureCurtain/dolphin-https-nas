# Dolphin HTTPS NAS — Product & Engineering Roadmap

## Completed Milestones (`v1.0.0` – `v2.3.7`)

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

---

## Upcoming Commercial & Feature Phases

- [ ] **Phase 8 (`v2.4.0`) — Admin Settings, Storage Maintenance, Multi-Mode Mirroring & White-Labeling**
  - [ ] **Custom NAS Designation (`--name` CLI & Setup Option):** Allow specifying a custom server designation (e.g., `--name office-vault`) during install/setup to advertise `<name>.local` aliases and label multi-NAS deployments without renaming the host OS
  - [ ] **Unified Admin Settings & Maintenance Center:** Consolidate post-install drive, backup, security, and maintenance controls into a single tabbed Admin Settings screen
  - [ ] **Storage Pool & Drive Availability Manager:**
    - [ ] Toggle configured drives **Online / Offline (Maintenance Mode)** without removing user permissions
    - [ ] Host folder browser with read/write verification + live disk usage bars and **90%-full capacity warning**
    - [ ] Per-user gigabyte storage quotas for sandboxed user vaults
  - [ ] **Flexible Multi-Mode Mirroring & Sync Rules:**
    - [ ] Support **One-Way Additive Copy** (protects against accidental deletions), **Exact One-Way Mirror** (syncs deletions), and **Two-Way Bi-Directional Sync** (newest file wins)
    - [ ] Configurable version retention depth (`1–20` snapshots), file/folder exclusion patterns (`*.tmp`, etc.), and last-run status/error logs per job
  - [ ] **System Maintenance & Disaster Recovery:**
    - [ ] One-click **"Empty All Trash Bins"** and **"Prune Old File Versions"** disk cleanup tools
    - [ ] One-click **Export / Restore NAS Configuration (`.zip`)** (`config.json`, `share_links.json`, and `certs/`) for 60-second hardware migrations
    - [ ] Manual TLS leaf certificate rotation, downloadable `audit.log` report, and configurable session timeout / lockout thresholds
  - [ ] **Commercial White-Label Branding:** Upload custom company logo, set custom NAS title, and customize client Drop-Box header directly in the Admin UI

- [ ] **Phase 9 (`v2.5.0`) — Off-Site Encrypted Sync & Mobile Photo Auto-Upload**
  - [ ] Optional encrypted off-site backup target (Backblaze B2 / S3 / SFTP via Rclone) for 3-2-1 disaster recovery
  - [ ] One-tap **"Sync Camera Roll to My Private Vault"** uploader for iPhone & Android PWA users over Wi-Fi

---

## Go-To-Market & $0-Capital Launch Checklist

- [x] Publish `COMMERCIAL_LICENSE.txt` and `ADMIN_AND_USER_MANUAL.md` on Gumroad ($0 upfront)
- [x] Add Commercial Licensing & Remote Setup pricing section to `README.md`
- [ ] Post local setup service ad on **KSL Classifieds** (Northern Utah — Computer / Tech Services)
- [ ] Post local setup service ad on **Facebook Marketplace** (Box Elder & Cache Valley)
- [ ] Publish freelance deployment gig on **Fiverr / Upwork**

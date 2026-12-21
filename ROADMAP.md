# Dolphin HTTPS NAS — Product & Engineering Roadmap

## Completed Milestones (`v1.0.0` – `v2.7.0`)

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

- [x] **Phase 8 (`v2.4.0` – `v2.4.5`) — Licensing Notices, Custom NAS Discovery, Storage Pool, Multi-Mode Sync & White-Labeling**
  - [x] **GPLv3 vs. Commercial License Notice (`$79` Gumroad Hotlink):** Displayed in Windows graphical installer (`InfoBeforeFile`), Linux `.deb`/`.pkg.tar.zst` post-install, macOS `.dmg`, and First-Time Setup / System modals
  - [x] **Custom NAS Designation & Zeroconf Broadcast (`--name` CLI & Setup Option):** Advertises `<name>.local` aliases and `_https._tcp` / `_webdavs._tcp` discovery records without renaming the host OS
  - [x] **Universal Dual-Stack IPv4 & IPv6 Socket (`IPV6_V6ONLY=0`):** Listens simultaneously on IPv4 and IPv6 across Windows, Linux, and macOS
  - [x] **Storage Pool & Drive Availability Manager:** Toggle configured drives **Online / Offline (Maintenance Mode)** without removing user permissions, auto-detect newly attached hardware drives/volumes, migrate sandboxed user vaults across drives, and monitor live disk usage bars with **90%-full capacity warning**
  - [x] **Flexible Multi-Mode Mirroring & Sync Rules:** Support **One-Way Additive Copy**, **Exact One-Way Mirror** (syncs deletions), and **Two-Way Bi-Directional Sync** (newest file wins) with wildcard exclusion patterns (`*.tmp`, etc.) and per-job last-run status logs
  - [x] **System Maintenance & Disaster Recovery:** One-click **"Empty All Trash Bins"**, **"Prune Old File Versions"**, and **Export / Restore NAS Configuration (`.zip`)** (`data/` and `certs/`)
  - [x] **Commercial White-Label Branding:** Upload custom company logo, set custom NAS title, and customize client Drop-Box header directly in the Admin UI

- [x] **Phase 9 (`v2.5.0` – `v2.5.2`) — Off-Site Encrypted Sync, Secure Mobile Camera Roll Ingestion & Multi-Page Website**
  - [x] **Clean CLI Setup Exit & Stale-Port Reclaim:** Exit immediately after `--install-service` / `--apply-firewall` / `--trust-cert` / `--install-cron` administrative commands and automatically reclaim stale port `8443` listeners on startup
  - [x] **WebDAV Dotfile Filter & Symlink Support (`--links`):** Skip hidden dotfiles during WebDAV `PROPFIND` listings and enable `--links` in Rclone drive mappers so large project folders transfer without interruption
  - [x] **Fast `ZIP_STORED` Archiving & `"Building .zip..."` Feedback:** Stage temporary `.zip` archives on real disk with `ENOSPC` protection, `ZIP_STORED` speed, and visual button feedback
  - [x] **Encrypted Off-Site 3-2-1 Backup Target:** Backblaze B2 / S3 / SFTP off-site sync via Rclone (`rclone_offsite`)
  - [x] **Isolated Mobile Vault & AV Scan Gate (`Mobile_Uploads/`):** Route mobile uploads into isolated `Mobile_Uploads/` sandbox subfolders and scan all mobile uploads and mobile file edits via host AV (`ClamAV` / `Windows Defender MpCmdRun`) plus built-in magic-byte/polyglot detection with automatic quarantine
  - [x] **Mobile Sync Clients, Responsive Portrait UI & Root CA Download:** One-tap PWA **📱 Sync Camera Roll** uploader (`/api/mobile/sync-camera`), `100dvh` mobile layout, 1-tap `Download Root CA Cert (.pem)` button, and `@reboot` cron / Windows `ONSTART` boot recovery script
  - [x] **Multi-Page SecureCurtain Commercial Website (`website/`):** Complete 5-page product, security, mobile AV gate, and Gumroad licensing/turnkey setup website

- [x] **Phase 10 (`v2.6.0` – `v2.6.2`) — Thick Client Desktop Agent, Watchdog & Auto-Reconnect Extension**
  - [x] **Thick Client Desktop Folder-Redirection Agent (`desktop-agent/desktop_agent.py`):** Cross-platform agent (Windows, Linux, macOS) to transparently redirect user folders (`Desktop`, `Documents`, `Pictures`, `Downloads`) onto Dolphin NAS shares with `--dry-run` and `--restore` rollback
  - [x] **Service Watchdog Daemon & Deep Security/Crash Logger (`watchdog_logger.py`):** Monitors core services, auto-heals stalled schedulers, detects unclean crashes/restarts, logs every successful and failed login attempt (`watchdog_security.jsonl`), and provides 1-click log download in the Admin UI
  - [x] **Auto-Reconnect Browser Companion Extension (`browser-extension/`):** Manifest V3 extension for Chrome, Opera, Brave, Edge, and Firefox that detects server restarts and automatically reconnects open tabs seamlessly
  - [x] **Admin Private Sandbox Exposure (`My Private Files`):** Exposes `My Private Files` (`Mobile_Uploads/`) in the Left Places sidebar for admin accounts as well as standard users

- [x] **Phase 11 (`v2.7.0`) — Advanced Quotas, 1-Click Agent Download & Security Audit Polish**
  - [x] **1-Click Desktop Agent Download (`/api/agent/download`):** Download `dolphin-desktop-agent.py` directly from the **System** modal and GitHub Releases
  - [x] **Per-User Gigabyte Storage Quotas (`/api/admin/quotas`):** Configure max GB limits per user private sandbox inside **Users & 2FA** and enforce HTTP `507` quota limits across web uploads, mobile camera sync, and WebDAV
  - [x] **Manual TLS Leaf Certificate Rotation (`/api/admin/certs/rotate-leaf`):** Regenerate `cert.pem`/`key.pem` on demand with updated LAN IPs/hostnames while keeping `rootCA.pem` trusted
  - [x] **Live Watchdog Event Viewer & Configurable Security Policy (`/api/admin/security-policy`):** Live filterable service/crash/login feed inside **System** plus adjustable idle session timeout, max failed login attempts, and lockout duration

---

## Go-To-Market & $0-Capital Launch Checklist

- [x] Publish `COMMERCIAL_LICENSE.txt` and `ADMIN_AND_USER_MANUAL.md` on Gumroad ($0 upfront)
- [x] Add Commercial Licensing & Remote Setup pricing section to `README.md`
- [x] Build multi-page SecureCurtain commercial website (`website/`) with Gumroad checkout & turnkey setup links
- [X] Host `website/` for free on **GitHub Pages** or **Cloudflare Pages**
- [ ] Post local setup service ad on **KSL Classifieds** (Northern Utah — Computer / Tech Services)
- [ ] Post local setup service ad on **Facebook Marketplace** (Box Elder & Cache Valley)
- [ ] Publish freelance deployment gig on **Fiverr / Upwork**

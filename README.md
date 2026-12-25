# 🐬 Dolphin HTTPS NAS

> 🌐 **Official Website & Commercial Licensing:** [https://pages.dev](https://pages.dev) • [Commercial & White-Label License ($79)](https://gumroad.com) • [Latest Releases](https://github.com)

**A hardened, cross-platform, self-hosted web NAS with a native KDE Dolphin Breeze Dark interface—running 100% over encrypted HTTPS.**

Turn any Arch Linux, Debian/Ubuntu, Windows, or macOS computer into a zero-bloat, two-way personal cloud drive accessible from any modern web browser on your local network.

-----
### CLI Administration Flags
```bash
dolphin-nas --name office-vault      # Advertise custom <name>.local mDNS alias
dolphin-nas --trust-cert             # Install local Root CA into OS trust store
sudo dolphin-nas --apply-firewall    # Restrict port 8443 strictly to LAN subnets
dolphin-nas --install-service        # Register always-on OS background service
dolphin-nas --install-cron           # Install @reboot / boot recovery task
```

---
## Commercial Licensing, White-Label & Turnkey Setup

Dolphin HTTPS NAS is free and open-source for personal and standard GPLv3 use. For businesses, IT consultants, and OEMs, we offer commercial licensing and hands-on deployment services:

- **Commercial & White-Label License ($79 one-time):** Modify branding/logos, deploy internally across unlimited company machines, or bundle Dolphin NAS into commercial hardware/software offerings without open-sourcing your proprietary customizations.
  - 👉 **[Purchase Commercial License Online] https://curtainbug.gumroad.com/l/mebmvx  **
- **Remote Business Setup & Drive Mapping ($199 flat fee):** Complete remote installation on your existing Windows, Linux, or macOS computer—including mapped `Z:\` network drives on office PCs, private employee sandboxes, TOTP 2FA, and automated backup schedules (zero monthly cloud fees).
- **$299 On-Site Northern Utah Setup (covers Tremonton, Garland, Brigham City, and Logan) Add +$50 for Weber County.** 
- **Turnkey Pre-Configured Mini PC Vault ($859+):** Plug-and-play office NAS appliance pre-loaded with Dolphin HTTPS NAS, backup drive, and printed quick-start guide.

📩 **Sales, Invoices & Custom Quotes:** Email **`securecurtainos.bugs@gmail.com`**

---
## 📸 Screenshots

### KDE Dolphin Breeze Dark File Manager & Private Mobile Vault
![Dolphin HTTPS NAS File Manager](Screenshots/Home.png)

![My Private Files & Isolated Mobile Uploads Vault](Screenshots/MyPrivateFiles.png)

### Storage Pool, Automated Backups & Multi-User RBAC / Quotas
![Storage Pool & Drive Availability Manager](Screenshots/StorageShares.png)

![Scheduled Mirror, Two-Way & Off-Site 3-2-1 Backups](Screenshots/Backups.png)

![Users, TOTP 2FA & Per-User Gigabyte Quotas](Screenshots/Users.png)

### System Telemetry, Watchdog Logger & 2FA Login
![Host Telemetry, Drive Mappers & Security Policy](Screenshots/HostTelemetry1.png)

![Live Service Watchdog & Login Activity Feed](Screenshots/HostTelemetry2.png)

![HTTPS-Only Login & Authenticator 2FA](Screenshots/Login.png)

## ✨ Key Features

* **🔒 Strict HTTPS-Only Architecture (Zero HTTP):** Automatically generates a ECDSA P-256 self-signed X.509 certificate on first boot with Subject Alternative Names (SANs) tailored to your machine's local LAN IP addresses.
* **Universal Dual-Stack IPv4 & IPv6 Networking:** Binds a true dual-stack socket (`IPV6_V6ONLY=0`) with automatic Zeroconf/mDNS broadcasting (`_https._tcp` & `_webdavs._tcp`), allowing IPv4-only and IPv6-only devices across Windows, Linux, and macOS to connect simultaneously via `https://<hostname>.local:8443` or direct LAN IPs.

* **🎨 KDE Dolphin Breeze Dark UI:** Pure HTML5, CSS3, and vanilla JavaScript (zero external CDNs or tracking) replicating Dolphin's toolbar, breadcrumb location bar, Left Places sidebar, live disk usage bar, Icons/Details view modes, right-click context menu, drag-and-drop uploads, and live media preview panel.
* **💾 Multi-Drive, Folder & Pool Support:** Serve your home directory, external drives, or storage pools as separate named shares—add or remove storage roots anytime from the web UI.
* **🛡️ Defense-in-Depth Security:**
  * **Argon2id** password hashing (14+ character minimum) with IP-based brute-force lockout.
  * `__Host-` prefixed, `HttpOnly`, `Secure`, `SameSite=Strict` session cookies + per-session `X-CSRF-Token` validation.
  * Strict `Content-Security-Policy`, `Strict-Transport-Security`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer` headers.
  * Canonical path-jail containment (`is_relative_to`) blocking symlink escapes and sensitive dotfiles (`.ssh`, `.gnupg`, `.pki`, `.bashrc`, `.config`, `AppData`, and NAS app/cert directories).
* **🧱 Built-In Cross-Platform Firewall & Service CLI:** One-flag setup automatically detects Linux (`ufw` / `firewalld` / `nftables`), Windows Defender Firewall, or macOS (`pf`) to lock port `8443` strictly to your local subnet and register a background startup service.

---

## 📦 Installation

Download the installer for your operating system from the [Releases](https://github.com) page:

- **Windows 10/11:** Run `DolphinNAS-2.7.0-Windows-Setup.exe` (automatically configures LAN-only Windows Firewall rules and startup task).
- **Arch Linux:**
  ```bash
  sudo pacman -U dolphin-nas-2.7.0-1-x86_64.pkg.tar.zst
  sudo dolphin-nas --apply-firewall
  dolphin-nas --install-service
  ```
- **Debian / Ubuntu:**
  ```bash
  sudo apt install ./dolphin-nas_2.7.0_amd64.deb
  sudo dolphin-nas --apply-firewall
  dolphin-nas --install-service
  ```
- **macOS:** Open `DolphinNAS-2.7.0-macOS.dmg` and drag `DolphinNAS.app` to Applications.

Open **`https://localhost:8443`** on the host (or **`https://<hostname>.local:8443`** from another device on your Wi-Fi) to create your admin account and add your storage folders.

---

## License

Released under the **GNU General Public License v3.0 (GPL-3.0)**. Commercial & White-Label Licenses ($79 one-time) are available **[on Gumroad](https://gumroad.com)**, or contact **`securecurtainos.bugs@gmail.com`** for turnkey deployment and custom quotes.

---

---

## 🛠️ Running From Source

```bash
git clone https://github.com
cd dolphin-https-nas
python -m venv venv
source venv/bin/activate   # On Windows: .\venv\Scripts\activate
pip install -r requirements.txt

# Optional: Lock OS firewall to local LAN & install background startup service
sudo python server.py --apply-firewall
python server.py --install-service

# Or run directly in foreground
python server.py
```

---

## 🚀 First-Time Setup

1. Open **`https://127.0.0.1:8443`** (or **`https://<YOUR-LAN-IP>:8443`** from another device on your Wi-Fi) in a modern browser.
2. Accept the self-signed local TLS certificate warning.
3. Create your **Admin Username**, **Password** (minimum 14 characters), and your initial **Storage Folder or Drive** (e.g., `~`, `/mnt/nas`, or `D:\`).
4. Click **Storage** in the top toolbar at any time to add additional drives, folders, or storage pools.

---

## 📄 License

Distributed under the **GNU General Public License v3.0 (GPL-3.0)**.
# Dolphin HTTPS NAS (`v2.7.0`)

A lightweight, cross-platform, self-hosted **HTTPS Network Attached Storage (NAS)** server featuring a dark **KDE Dolphin Like** web interface, native **WebDAV** drive mounting, zero-config **`.local` mDNS** discovery, automated backups, file versioning, multi-user RBAC, and **TOTP Two-Factor Authentication (2FA)**—with **zero external CDNs** and **zero cloud dependencies**.

---

## Core Features

### KDE Dolphin Like Web Interface
- **Breeze Dark File Manager:** Icons & Details views, breadcrumb navigation, real-time filter, and recursive subfolder search (`*.py`, wildcards).
- **Split-Pane (`F3`) Transfers:** Side-by-side dual-pane browser for instant cross-drive Copy and Move operations.
- **Multi-Select & Desktop Hotkeys:** Checkbox batch bar (`Download .zip`, `Copy -> Split`, `Move -> Split`, `Trash Selected`) plus native hotkeys (`Ctrl+C`, `Ctrl+X`, `Ctrl+V`, `Ctrl+A`, `F2`, `Delete`, `Backspace`, `F5`).
- **Built-In Media, Docs & Code Tools:**
  - **HTTP Range Media Player** with continuous audio playlist queue (`Prev` / `Next` / auto-advance).
  - **In-Browser PDF Viewer** and **Markdown Renderer** with one-click switch to raw editing.
  - **16 MB Code & Text Editor** with automatic version snapshots before saving.
  - **Archive Tools & Verification:** Right-click `.zip` compression, `.zip`/`.tar.gz` extraction, and one-click **SHA-256 / MD5** checksum calculation.

### Native OS & Mobile Mounting
- **Zero-Config `.local` Access:** Connect from any device on your LAN at `https://<hostname>.local:8443`—no router static-IP setup required.
- **Built-In HTTPS WebDAV (`/webdav/`):** Mount your NAS directly as a native drive (`Z:\` in Windows File Explorer, `webdavs://<hostname>.local:8443/webdav/` in File Manager, or macOS Finder).
- **Progressive Web App (PWA):** Installable as a standalone app on Android, iOS, Windows, and Linux.

### Reliability & Automated Backups
- **Safe Trash Bin & Restore:** Deleted files move to `.dolphin_trash` per share with one-click restore.
- **Automatic File Versioning:** Keeps the last 5 timestamped snapshots in `.dolphin_versions` whenever files are overwritten or edited.
- **Scheduled Mirror Backups:** Automated background folder-to-folder sync jobs across drives with manual `Run Now` triggers.

### Zero-Trust LAN Security
- **Auto-Renewing ECDSA P-256 TLS:** Automatically generates and refreshes SAN certificates whenever your host LAN IP or `.local` hostname changes.
- **Multi-User RBAC & TOTP 2FA:** Admin and standard user accounts with per-share `Read-Only`, `Read/Write`, or `No Access` permissions, plus RFC 6238 authenticator-app 2FA.
- **Expiring Share Links & Upload Drop-Boxes:** Generate time-limited, PIN-protected file download links (`/s/...`) or upload-only folder drop-boxes (`/drop/...`) that persist across restarts.
- **Live Telemetry & Security Audit Log:** Real-time CPU, RAM, uptime, active session revocation, and append-only login/share audit logs.

### Encrypted Off-Site 3-2-1 Backups & Fast Archiving (`v2.5.0+`)
- **Off-Site 3-2-1 Cloud Sync (`rclone_offsite`):** Schedule encrypted off-site backups to Backblaze B2, AWS S3, Wasabi, or SFTP via Rclone alongside local additive, exact mirror, and two-way sync jobs.
- **Fast `ZIP_STORED` Archiving & WebDAV Symlinks (`--links`):** Stages multi-gigabyte `.zip` archives on real disk with `ENOSPC` protection, filters un-downloadable dotfiles in WebDAV `PROPFIND`, and preserves project symlinks in Rclone drive mappers.
- **Power-Outage Boot Recovery (`--install-cron`):** Installs `@reboot` cron jobs (Linux/macOS) or startup tasks (Windows) and automatically reclaims stale port `8443` listeners on startup.

### Isolated Mobile Vault & Automated AV Scan Gate (`v2.5.0+`)
- **Quarantined `Mobile_Uploads/` Sandbox:** One-tap **📱 Sync Camera Roll** PWA uploader (`/api/mobile/sync-camera`) routes iOS and Android uploads into each user's isolated `My Private Files/Mobile_Uploads/` folder.
- **Mandatory Host AV & Polyglot Scan Gate (`mobile_security.py`):** Automatically scans all mobile uploads and mobile file edits using host **ClamAV** (`clamdscan`/`clamscan`) or **Windows Defender** (`MpCmdRun.exe`), plus built-in executable/script magic-byte detection with automatic quarantine.
- **Mobile Portrait Layout & 1-Tap Root CA Download:** Responsive `100dvh` mobile interface and 1-click `DolphinNAS-RootCA.pem` download for native trust on Android and iOS browsers.

### Thick Client Desktop Agent, Watchdog & Browser Extension (`v2.6.0+`)
- **Thick Client Desktop Folder-Redirection Agent (`desktop-agent/desktop_agent.py`):** Downloadable directly from the **System** modal (`/api/agent/download`) or GitHub Releases to redirect `Desktop`, `Documents`, `Pictures`, and `Downloads` onto Dolphin NAS shares with `--dry-run` and `--restore` rollback.
- **Service Watchdog & Deep Security/Crash Logger (`watchdog_logger.py`):** Continuously monitors core services, auto-restarts stalled schedulers, detects unclean crashes/restarts, and records structured service and login events (`watchdog_security.jsonl`) with a live filterable feed and 1-click download in **System**.
- **Auto-Reconnect Browser Extension (`browser-extension/`):** Manifest V3 companion extension for Chrome, Opera, Brave, Edge, and Firefox that detects server restarts and automatically reconnects open tabs.

### Storage Quotas, Leaf Cert Rotation & Security Policy (`v2.7.0`)
- **Per-User Gigabyte Storage Quotas:** Set max GB storage limits per user sandbox inside **Users & 2FA**, enforced (`HTTP 507`) across web uploads, mobile camera sync, and WebDAV.
- **Manual TLS Leaf Certificate Rotation:** Regenerate `cert.pem` and `key.pem` on demand with updated LAN IPs or hostnames while keeping `rootCA.pem` trusted across existing client devices.
- **Configurable Session & Lockout Policy:** Customize idle session timeout, max failed login attempts, and lockout duration directly from the **System** modal.

---

## Quick Installation

Download the installer for your operating system from the [Releases](https://github.com) page:

- **Windows 10/11:** Run `DolphinNAS-2.7.0-Windows-Setup.exe` (automatically configures LAN-only Windows Firewall rules and startup task).
- **Arch Linux:**
  ```bash
  sudo pacman -U dolphin-nas-2.7.0-1-x86_64.pkg.tar.zst
  sudo dolphin-nas --apply-firewall
  dolphin-nas --install-service
  ```
- **Debian / Ubuntu:**
  ```bash
  sudo apt install ./dolphin-nas_2.7.0_amd64.deb
  sudo dolphin-nas --apply-firewall
  dolphin-nas --install-service
  ```
- **macOS:** Open `DolphinNAS-2.7.0-macOS.dmg` and drag `DolphinNAS.app` to Applications.

Open **`https://localhost:8443`** on the host (or **`https://<hostname>.local:8443`** / direct LAN IPv4 or IPv6 address from any device on your Wi-Fi) to create your admin account and add your storage folders.


---

## License

Released under the **GNU General Public License v3.0 (GPL-3.0)**. Commercial & White-Label Licenses ($79 one-time) are available **[on Gumroad](https://curtainbug.gumroad.com/l/mebmvx)**, or contact **`securecurtainos.bugs@gmail.com`** for turnkey deployment and custom quotes.

---


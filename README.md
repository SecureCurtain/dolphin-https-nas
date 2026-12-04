# 🐬 Dolphin HTTPS NAS

**A hardened, cross-platform, self-hosted web NAS with a native KDE Dolphin Breeze Dark interface—running 100% over encrypted HTTPS.**

Turn any Arch Linux, Debian/Ubuntu, Windows, or macOS computer into a zero-bloat, two-way personal cloud drive accessible from any modern web browser on your local network.

---
## Commercial Licensing, White-Label & Turnkey Setup

Dolphin HTTPS NAS is free and open-source for personal and standard GPLv3 use. For businesses, IT consultants, and OEMs, we offer commercial licensing and hands-on deployment services:

- **Commercial & White-Label License ($79 one-time):** Modify branding/logos, deploy internally across unlimited company machines, or bundle Dolphin NAS into commercial hardware/software offerings without open-sourcing your proprietary customizations.
  - 👉 **[Purchase Commercial License Online] https://curtainbug.gumroad.com/l/mebmvx  **
- **Remote Business Setup & Drive Mapping ($150 flat fee):** Complete remote installation on your existing Windows, Linux, or macOS computer—including mapped `Z:\` network drives on office PCs, private employee sandboxes, TOTP 2FA, and automated backup schedules (zero monthly cloud fees).
- **Turnkey Pre-Configured Mini PC Vault ($659+):** Plug-and-play office NAS appliance pre-loaded with Dolphin HTTPS NAS, backup drive, and printed quick-start guide.

📩 **Sales, Invoices & Custom Quotes:** Email **`securecurtainos.bugs@gmail.com`**

---

## ✨ Key Features

* **🔒 Strict HTTPS-Only Architecture (Zero HTTP):** Automatically generates a 4096-bit RSA self-signed X.509 certificate on first boot with Subject Alternative Names (SANs) tailored to your machine's local LAN IP addresses.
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

Download the latest package for your OS from the [**Releases**](../../releases) page:

### 🪟 Windows 11 / 10
1. Run `DolphinNAS-1.0.0-Windows-Setup.exe`.
2. Leave the post-install checkbox enabled to automatically configure Windows Defender Firewall (`LocalSubnet` only) and start Dolphin NAS on login.

### 🐧 Arch Linux
```bash
sudo pacman -U dolphin-nas-1.0.0-1-x86_64.pkg.tar.zst
sudo dolphin-nas --apply-firewall
dolphin-nas --install-service
sudo loginctl enable-linger \$USER
```

### 🐧 Debian / Ubuntu
```bash
sudo apt install ./dolphin-nas_1.0.0_amd64.deb
sudo dolphin-nas --apply-firewall
dolphin-nas --install-service
sudo loginctl enable-linger \$USER
```

### 🍎 macOS
1. Open `DolphinNAS-1.0.0-macOS.dmg` and drag **DolphinNAS** into **Applications**.
2. Lock down the firewall and register the LaunchAgent:
   ```bash
   sudo /Applications/DolphinNAS.app/Contents/MacOS/DolphinNAS --apply-firewall
   /Applications/DolphinNAS.app/Contents/MacOS/DolphinNAS --install-service
   ```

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
# Dolphin HTTPS NAS (`v2.0.0`)

A lightweight, cross-platform, self-hosted **HTTPS Network Attached Storage (NAS)** server featuring a dark **KDE Dolphin** web interface, native **WebDAV** drive mounting, zero-config **`.local` mDNS** discovery, automated backups, file versioning, multi-user RBAC, and **TOTP Two-Factor Authentication (2FA)**—with **zero external CDNs** and **zero cloud dependencies**.

---

## Core Features

### KDE Dolphin Web Interface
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
- **Built-In HTTPS WebDAV (`/webdav/`):** Mount your NAS directly as a native drive (`Z:\` in Windows File Explorer, `webdavs://<hostname>.local:8443/webdav/` in KDE Dolphin, or macOS Finder).
- **Progressive Web App (PWA):** Installable as a standalone app on Android, iOS, Windows, and Linux.

### Reliability & Automated Backups
- **Safe Trash Bin & Restore:** Deleted files move to `.dolphin_trash` per share with one-click restore.
- **Automatic File Versioning:** Keeps the last 5 timestamped snapshots in `.dolphin_versions` whenever files are overwritten or edited.
- **Scheduled Mirror Backups:** Automated background folder-to-folder sync jobs across drives with manual `Run Now` triggers.

### Zero-Trust LAN Security
- **Auto-Renewing 4096-Bit RSA TLS:** Automatically generates and refreshes SAN certificates whenever your host LAN IP or `.local` hostname changes.
- **Multi-User RBAC & TOTP 2FA:** Admin and standard user accounts with per-share `Read-Only`, `Read/Write`, or `No Access` permissions, plus RFC 6238 authenticator-app 2FA.
- **Expiring Share Links & Upload Drop-Boxes:** Generate time-limited, PIN-protected file download links (`/s/...`) or upload-only folder drop-boxes (`/drop/...`) that persist across restarts.
- **Live Telemetry & Security Audit Log:** Real-time CPU, RAM, uptime, active session revocation, and append-only login/share audit logs.

---

## Quick Installation

Download the latest **`v2.0.0`** package for your operating system from the [Releases](https://github.com) page:

- **Windows 10/11:** Run `DolphinNAS-2.0.0-Windows-Setup.exe` (automatically configures LAN-only Windows Firewall rules and startup task).
- **Arch Linux:**
  ```bash
  sudo pacman -U dolphin-nas-2.0.0-1-x86_64.pkg.tar.zst
  dolphin-nas --apply-firewall --install-service
  ```
- **Debian / Ubuntu:**
  ```bash
  sudo apt install ./dolphin-nas_2.0.0_amd64.deb
  dolphin-nas --apply-firewall --install-service
  ```
- **macOS:** Open `DolphinNAS-2.0.0-macOS.dmg` and drag `DolphinNAS.app` to Applications.

Open **`https://localhost:8443`** on the host (or **`https://<hostname>.local:8443`** from another device on your Wi-Fi) to create your admin account and add your storage folders.

---

## License

Released under the **GNU General Public License v3.0 (GPL-3.0)**. Commercial white-label licenses are available ** https://curtainbug.gumroad.com/l/mebmvx **, or contact **`securecurtainos.bugs@gmail.com`** for turnkey deployment and custom quotes.

---


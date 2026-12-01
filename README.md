# 🐬 Dolphin HTTPS NAS

**A hardened, cross-platform, self-hosted web NAS with a native KDE Dolphin Breeze Dark interface—running 100% over encrypted HTTPS.**

Turn any Arch Linux, Debian/Ubuntu, Windows, or macOS computer into a zero-bloat, two-way personal cloud drive accessible from any modern web browser on your local network.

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

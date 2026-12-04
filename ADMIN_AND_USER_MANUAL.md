# Dolphin HTTPS NAS (`v2.3.0`) — Complete Administrator & User Manual

Welcome to **Dolphin HTTPS NAS**—a private, self-hosted file server that turns any Windows, Linux, or macOS computer into an encrypted Network Attached Storage (NAS) vault with **zero monthly cloud fees**, **zero external CDNs**, and **zero router configuration**.

---

## Part 1: "2nd-Grader Easy" Installation & First-Time Setup

### 1. Install on Your Host Computer
Download the **`v2.3.0`** installer matching your host computer from the [GitHub Releases](https://github.com) page:

- **Windows 10 / 11:**
  1. Double-click **`DolphinNAS-2.3.0-Windows-Setup.exe`**.
  2. Check **"Create a desktop shortcut"** if desired.
  3. On the final screen, leave **"Trust local HTTPS certificate, configure LAN firewall, and start NAS on login"** checked and click **Finish**.
  4. Your default web browser will open automatically to **`https://localhost:8443`** with a trusted green padlock.
- **Arch Linux:**
  ```bash
  sudo pacman -U dolphin-nas-2.3.0-1-x86_64.pkg.tar.zst
  sudo systemctl enable --now avahi-daemon
  sudo dolphin-nas --trust-cert --apply-firewall --install-service
  ```
- **Debian / Ubuntu:**
  ```bash
  sudo apt install ./dolphin-nas_2.3.0_amd64.deb
  sudo systemctl enable --now avahi-daemon
  sudo dolphin-nas --trust-cert --apply-firewall --install-service
  ```
- **macOS:**
  1. Open **`DolphinNAS-2.3.0-macOS.dmg`** and drag **DolphinNAS.app** into **Applications**.
  2. Launch **DolphinNAS**—your browser will open automatically to **`https://localhost:8443`**.

### 2. First-Time Account & Storage Setup (Takes 30 Seconds)
1. When **`https://localhost:8443`** opens, you will see the **First-Time NAS Setup** screen.
2. Enter an **Admin Username** (at least 3 characters) and a strong **Admin Password** (at least 14 characters).
3. Give your primary drive a friendly name (for example, `Main Storage`).
4. Notice the **Folder Path** box is already pre-filled with a ready-to-use default folder (such as `C:\Users\<YourName>\DolphinNAS` on Windows or `/home/<user>/DolphinNAS` on Linux/Mac). You can keep that default or type any external/secondary drive path (like `D:\Vault` or `/mnt/media`)—Dolphin NAS creates the folder automatically if it does not exist yet.
5. Click **Create Admin & Start NAS**.

### 3. Connecting From Other Computers, Phones & Tablets (Zero Router Setup)
You do **not** need to log into your router or assign static IP addresses:
1. Click **System** in the top toolbar of Dolphin NAS.
2. Look at the **Zero-Config Browser URL (.local)** card (for example, `https://officevault.local:8443`).
3. Open that exact `.local` link on any Windows, Mac, Linux, iPhone, or Android device connected to the same Wi-Fi or office network.
4. **Install as an App (PWA):** In Chrome, Edge, or Safari on your phone or desktop, click **Install App** / **Add to Home Screen** to run Dolphin NAS in its own full-screen window.

---

## Part 2: Mounting Your NAS as a Native Drive (`Z:\` / Finder / Dolphin)

Browse, edit, and save files straight from your computer's normal file manager without opening a web browser. Every OS mapper automatically downloads and trusts your NAS's **Local Root CA (`rootCA.pem`)** out of the box.

### Windows 10 / 11 File Explorer — One-Click `Z:\` Drive Mapper
1. From the Windows PC you want to map, open Dolphin NAS in your browser (`https://<hostname>.local:8443`) and click **System** in the top toolbar.
2. Click **`Windows Z:\ Mapper (.bat)`**.
3. Double-click the downloaded **`Connect-DolphinNAS-Drive-Z.bat`** file (and click **Yes** when Windows asks for Administrator permission).
4. The script automatically installs the Local Root CA certificate, installs **WinFsp & Rclone** (via `winget`) if not already present, asks for your Dolphin NAS username and password, and mounts **Drive `Z:`** under **This PC**.

### Linux (Arch, Debian, Ubuntu) — One-Click Drive Mapper (`.sh`)
1. Open Dolphin NAS in your browser (`https://<hostname>.local:8443`), click **System** → **`Linux Drive Mapper (.sh)`**.
2. Open a terminal in your `Downloads` folder and run:
   ```bash
   chmod +x Connect-DolphinNAS-Linux.sh && ./Connect-DolphinNAS-Linux.sh
   ```
3. The script trusts your Local Root CA (`trust anchor` on Arch or `update-ca-certificates` on Debian/Ubuntu) and opens `webdavs://<hostname>.local:8443/webdav/` directly in your file manager.

### macOS Finder — One-Click Drive Mapper (`.command`)
1. Open Dolphin NAS in Safari/Chrome (`https://<hostname>.local:8443`), click **System** → **`macOS Drive Mapper (.command)`**.
2. Double-click **`Connect-DolphinNAS-macOS.command`** (or run `chmod +x ~/Downloads/Connect-DolphinNAS-macOS.command && open ~/Downloads/Connect-DolphinNAS-macOS.command`).
3. The script adds your Local Root CA to the macOS System Keychain and connects **Finder** automatically.

### KDE Dolphin (Arch / Linux)
1. Open **Dolphin** and press **`Ctrl + L`** to focus the address bar.
2. Type `webdavs://<hostname>.local:8443/webdav/` and press **Enter**.
3. Enter your Dolphin NAS username and password. *(To mount a non-admin user's private sandbox directly, use `webdavs://<hostname>.local:8443/webdav/home_<username>/`.)*

### macOS Finder
1. In **Finder**, press **`Cmd + K`** (**Go → Connect to Server**).
2. Enter `https://<hostname>.local:8443/webdav/` and click **Connect**.

---

## Part 3: Managing Sandboxed Users, Permissions & 2FA

### 1. Creating Sandboxed Users (Zero Cross-User Data Leaks)
1. Click **Users & 2FA** in the top toolbar.
2. Enter a **Username** (3+ chars) and **Password** (14+ chars).
3. Choose the user's permission level:
   - **Private Sandbox Only (Zero Shared Drives):** Creates an isolated **`My Private Files`** vault (`home_<username>`) exclusively for that user. They cannot see, search, download, or access shared drives or any other user's files.
   - **Private Sandbox + All Shares (Read-Only):** Gives them their private vault plus read-only access to shared drives.
   - **Private Sandbox + All Shares (Read / Write):** Gives them their private vault plus full read/write access to shared drives.
4. Click **Add User**.

### 2. Enabling Authenticator-App Two-Factor Authentication (2FA)
1. Click **Users & 2FA** → **Setup 2FA Secret**.
2. Copy the Base32 secret key into **Google Authenticator**, **Aegis**, **Authy**, or **KeePassXC**.
3. Type the 6-digit code shown in your app and click **Verify & Enable**.

### 3. Monitoring & Revoking Logged-In Devices
1. Click **System** in the top toolbar and scroll to **Active Logged-In Devices**.
2. Review every active session's IP address and browser. Click **Revoke** next to any device to sign it out immediately.

---

## Part 4: Automated Backups, Versioning & Client Drop-Boxes

### Scheduled Folder-to-Folder Mirror Backups
1. Click **Backups** in the top toolbar.
2. Enter a job name (e.g., `Nightly Backup`), choose your **Source Share**, **Destination Share**, and interval in hours (e.g., `24`), then click **Add Backup Job**.
3. Dolphin NAS automatically copies new and updated files in the background—or click **Run Now** anytime.

### Restoring Deleted Files & Older File Versions
- **Trash Bin:** Click **Trash** in the left sidebar of any share, select a deleted file or folder, and click **Restore**.
- **Version History:** Dolphin NAS automatically saves the last 5 snapshots of any file before it is overwritten or edited. Right-click any file → **Version History...** → **Restore This Version**.

### Expiring Download Links & Upload-Only Client Drop-Boxes
- **File Download Link:** Right-click any **file** → **Share Link...** → choose expiration time and optional PIN → copy the `/s/...` URL.
- **Upload-Only Drop-Box:** Right-click any **folder** → **Share Link...** → copy the `/drop/...` URL. Clients or coworkers can upload files straight into that folder without seeing or downloading anything else on your NAS.

---

## Part 5: Everyday User Quick-Reference & Hotkeys

- **Dual-Pane Transfers (`F3`):** Press **`F3`** to open a second folder pane side-by-side, select files with checkboxes, and click **Copy → Split** or **Move → Split**.
- **Keyboard Shortcuts:**
  - `Ctrl + C` / `Ctrl + X` / `Ctrl + V` — Copy, Cut, and Paste files/folders
  - `Ctrl + A` — Select all items in current folder
  - `F2` — Rename selected item
  - `Delete` — Move selected item(s) to Trash
  - `Backspace` — Go up one folder
  - `F5` — Refresh current folder
- **Subfolder Wildcard Search:** Type a name or pattern (such as `*.pdf` or `invoice*`) in the top search bar and click **Search All**.
- **Media, PDFs & Checksums:** Double-click `.mp4`/`.mkv`/`.webm` videos, `.mp3`/`.flac`/`.wav` audio tracks (with automatic folder playlist queue), `.pdf` documents, or `.md` Markdown files to view/play them directly in your browser. Right-click any file → **Verify Checksum (SHA-256)** to verify file integrity.

---

## Part 6: Everything You Wanted to Know But Were Afraid to Ask (FAQ & Troubleshooting)

### Q1: What happens if my Wi-Fi router changes my NAS computer's IP address?
**Nothing breaks!** Every time Dolphin NAS starts, it checks your computer's current LAN IP addresses and `.local` hostname—and automatically refreshes its TLS certificate if your IP changed. As long as you bookmark **`https://<hostname>.local:8443`** instead of a raw IP number, you will never have to chase changing IP addresses or touch router settings.

### Q2: Why did my browser show a security warning the first time I opened `https://localhost:8443`?
Because your NAS runs on your private home/office network rather than a public domain name, it generates its own private 4096-bit RSA encryption certificate locally. Running the Windows installer (or running `dolphin-nas --trust-cert` as Administrator/root) imports that certificate into your computer's Trusted Root store so the warning disappears. On other devices on your Wi-Fi, you can either click **Advanced → Proceed** once or copy `certs/cert.pem` and trust it on that device.

### Q3: Can my NAS be hacked from the public internet?
**No, not by default.** Dolphin NAS is designed as a **zero-trust LAN vault**—it never opens UPnP ports on your router, never phones home to external servers, and configures your host firewall to allow connections **only from your private local network (`192.168.x.x`, `10.x.x.x`, `172.16-31.x.x`)**.

### Q4: How do I add a second hard drive or USB drive later?
1. Plug the drive into your host computer.
2. In Dolphin NAS, click **Manage Drives** in the left sidebar.
3. Give the drive a name (e.g., `USB Backup Drive`), enter its path (e.g., `E:\` on Windows or `/media/usb` on Linux), and click **Add Drive**.

### Q5: Can one user see another user's private files?
**No.** When you create a user with **Private Sandbox Only**, their files live inside an isolated `.dolphin_users/<username>/` jail. Both the web interface and the WebDAV server enforce strict path-jail checks and reject any attempt to browse outside their assigned folder.

### Q6: What command-line flags does `dolphin-nas` support?
- `--port 8443` — Run on a custom HTTPS port (default: `8443`)
- `--trust-cert` — Import `certs/cert.pem` into the OS Trusted Root certificate store
- `--apply-firewall` — Lock down the host firewall so only local LAN devices can connect
- `--install-service` — Register Dolphin NAS to start automatically in the background on boot/login
- `--no-browser` — Start the server without automatically opening a browser window

### Q7: Where are my configuration, passwords, and audit logs stored?
All settings live inside the **`data/`** folder next to the Dolphin NAS application (`data/config.json`, `data/share_links.json`, and `data/audit.log`), while your TLS keys live in **`certs/`**. Passwords and PINs are hashed with **Argon2id**—never stored in plain text.

### Q8: I forgot my admin password—how do I reset it?
1. Stop Dolphin NAS on the host computer.
2. Open `data/config.json` in a text editor (or delete `data/config.json` if you want to re-run the First-Time Setup wizard—your actual files on your storage drives will **not** be deleted).
3. Restart Dolphin NAS and set a new admin password.

### Q9: How do I get a Commercial / White-Label License or Paid Remote Setup?
Dolphin HTTPS NAS is licensed under **GNU GPLv3** for personal and standard open-source use. If you want to customize branding/logos, deploy across a business without GPL source-disclosure requirements, or book a hands-on remote setup session, email **`securecurtainos.bugs@gmail.com`** or visit our Commercial License page linked in `README.md`.

### Q10: How do I force-stop Dolphin NAS on Windows or Linux if a terminal window hangs on shutdown?
- **Windows (Installed `.exe`):** Open PowerShell or Command Prompt and run `taskkill /F /IM DolphinNAS.exe` (or `taskkill /F /IM python.exe` if running from Python source).
- **Linux (systemd user service):** Run `systemctl --user stop dolphin-nas` (or `pkill -9 -f DolphinNAS`).

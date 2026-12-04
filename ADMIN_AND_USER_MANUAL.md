# Dolphin HTTPS NAS (`v2.1.0`) — Administrator Setup & User Manual

Welcome to **Dolphin HTTPS NAS**—a private, self-hosted file server that turns any Windows, Linux, or macOS computer into an encrypted Network Attached Storage (NAS) vault with **zero monthly cloud fees**.

---

## Part 1: Administrator Installation & Initial Setup

### 1. Install on Your Host Computer
Download the installer matching your host computer's operating system:

- **Windows 10 / 11:** Double-click `DolphinNAS-2.1.0-Windows-Setup.exe`. Follow the prompts and keep **"Configure Windows Firewall (LAN only) and start NAS on login"** checked.
- **Arch Linux:**
  ```bash
  sudo pacman -U dolphin-nas-2.1.0-1-x86_64.pkg.tar.zst
  sudo systemctl enable --now avahi-daemon
  dolphin-nas --apply-firewall --install-service
  ```
- **Debian / Ubuntu:**
  ```bash
  sudo apt install ./dolphin-nas_2.1.0_amd64.deb
  sudo systemctl enable --now avahi-daemon
  dolphin-nas --apply-firewall --install-service
  ```
- **macOS:** Open `DolphinNAS-2.1.0-macOS.dmg`, drag **DolphinNAS.app** into **Applications**, and launch it.

### 2. First-Time Account & Storage Setup
1. Open a web browser on the host machine and go to **`https://localhost:8443`**.
2. Because Dolphin NAS generates a private, device-specific 4096-bit RSA TLS certificate on your local network, your browser will show a one-time self-signed certificate warning. Click **Advanced** → **Proceed to localhost (unsafe)**.
3. Enter your **Admin Username** and a strong **Admin Password (at least 14 characters)**.
4. Enter the full folder path of your first storage drive (for example, `D:\NAS_Storage` on Windows or `/mnt/storage` on Linux) and click **Complete Setup**.

### 3. Zero-Config `.local` Access From Other Devices
You do **not** need to configure static IP addresses in your router:
1. Click **System** in the top toolbar to view your exact **Zero-Config Browser URL** (for example, `https://officevault.local:8443`).
2. Open that URL on any Windows, Mac, Linux, iPhone, or Android device connected to the same Wi-Fi/LAN.
3. On phones or desktops, use your browser's **Install App / Add to Home Screen** option to install Dolphin NAS as a standalone app.

---

## Part 2: Mounting Your NAS as a Native Network Drive (WebDAV)

You can browse your NAS directly inside your computer's built-in file manager without opening a web browser.

### Windows 10 / 11 File Explorer (`Z:\` Drive)
1. Click **System** in the Dolphin NAS web toolbar and copy your **Native WebDAV Mount URL** (e.g., `https://officevault.local`).
2. Open **File Explorer** → right-click **This PC** → select **Map network drive...**
3. Choose drive letter **`Z:`**, paste `https://<hostname>.local:8443/webdav/<share-id>` (or `home_<username>` for a user's private sandbox), check **Connect using different credentials**, and click **Finish**.
4. Enter your Dolphin NAS username and password.

### KDE Dolphin (Arch / Linux)
1. Open **Dolphin** and press **`Ctrl + L`** to focus the address bar.
2. Type `webdavs://<hostname>.local:8443/webdav/` and press **Enter**.
3. Enter your Dolphin NAS username and password when prompted.

### macOS Finder
1. In **Finder**, press **`Cmd + K`** (**Go → Connect to Server**).
2. Enter `https://<hostname>.local:8443/webdav/` and click **Connect**.

---

## Part 3: Managing Users, Sandboxes & Two-Factor Authentication (2FA)

### 1. Creating Sandboxed Users (Zero Cross-User Data Leaks)
1. Click **Users & 2FA** in the top toolbar.
2. Enter a **Username** and a **Password (14+ characters)**.
3. Choose the user's access level:
   - **Private Sandbox Only (Zero Shared Drives):** Creates an isolated **`My Private Files`** vault exclusively for that user. They cannot see, search, or access shared drives or any other user's files.
   - **Private Sandbox + All Shares (Read-Only):** Gives them their private vault plus read-only access to shared drives.
   - **Private Sandbox + All Shares (Read / Write):** Gives them their private vault plus full read/write access to shared drives.
4. Click **Add User**.

### 2. Enabling Authenticator-App 2FA (TOTP)
1. Click **Users & 2FA** → **Setup 2FA Secret**.
2. Copy the Base32 secret key into **Google Authenticator**, **Aegis**, or **KeePassXC**.
3. Enter the 6-digit code shown in your app and click **Verify & Enable**.

### 3. Monitoring & Revoking Logged-In Devices
1. Click **System** in the top toolbar.
2. Scroll to **Active Logged-In Devices** to see every signed-in browser/device IP address.
3. Click **Revoke** next to any unfamiliar or old session to sign it out immediately.

---

## Part 4: Automated Backups, Versioning & Sharing

### Scheduled Folder-to-Folder Mirror Backups
1. Click **Backups** in the top toolbar.
2. Give the job a name (e.g., `Nightly Drive Backup`), pick the **Source Share**, **Destination Share**, and interval in hours (e.g., `24`).
3. Click **Add Backup Job**. Dolphin NAS automatically mirrors new and updated files in the background—or click **Run Now** anytime.

### Restoring Previous File Versions or Deleted Files
- **Deleted Files:** Click **Trash** in the left sidebar of any share, select the deleted item, and click **Restore**.
- **Overwritten / Edited Files:** Dolphin NAS automatically keeps the last 5 snapshots of every edited or overwritten file. Right-click any file → **Version History...** → **Restore This Version**.

### Expiring Download Links & Upload-Only Drop-Boxes
- **File Download Link:** Right-click any **file** → **Share Link...** → set an expiration timer and optional PIN → copy the `/s/...` link.
- **Upload-Only Drop-Box:** Right-click any **folder** → **Share Link...** → copy the `/drop/...` link. Clients or coworkers can upload files directly into that folder without seeing or downloading any other files on your NAS.

---

## Part 5: Daily User Quick-Reference

- **Split-Pane Transfers:** Press **`F3`** to open a second folder pane side-by-side, then use **Copy → Split** or **Move → Split**.
- **Keyboard Shortcuts:** `Ctrl+C` (Copy), `Ctrl+X` (Cut), `Ctrl+V` (Paste), `Ctrl+A` (Select All), `F2` (Rename), `Delete` (Move to Trash), `Backspace` (Parent Folder), `F5` (Refresh).
- **Subfolder Search:** Type a filename or wildcard (e.g., `*.pdf`) in the top search bar and press **Enter** or click **Search All**.
- **Checksums:** Right-click any file → **Verify Checksum (SHA-256)** to verify ISO or archive integrity.

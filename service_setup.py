#!/usr/bin/env python3
"""Cross-platform background startup service installer (Linux, Windows, macOS)."""

import ctypes
import os
import platform
import subprocess
import sys
from pathlib import Path

def install_linux_service(app_dir: Path, python_exe: Path, port: int) -> None:
    service_dir = Path.home() / ".config" / "systemd" / "user"
    service_dir.mkdir(parents=True, exist_ok=True)
    service_file = service_dir / "dolphin-nas.service"

    unit = (
        "[Unit]\n"
        "Description=Dolphin HTTPS Self-Hosted NAS\n"
        "After=network-online.target\n"
        "Wants=network-online.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"WorkingDirectory={app_dir}\n"
        f"ExecStart={python_exe} {app_dir / 'server.py'} --host :: --port {port} --no-browser\n"
        "Restart=always\n"
        "RestartSec=1\n"
        "StandardOutput=append:/tmp/dolphin-nas.log\n"
        "StandardError=append:/tmp/dolphin-nas.log\n\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )

    service_file.write_text(unit, encoding="utf-8")

    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", "dolphin-nas.service"], check=True)
    print(f"[Linux/systemd] Installed and started user service: {service_file}")
    print("Tip: Run 'sudo loginctl enable-linger $USER' so it starts at boot before login.")


def install_windows_service(app_dir: Path, python_exe: Path, port: int) -> None:
    pythonw = python_exe.with_name("pythonw.exe")
    runner = pythonw if pythonw.exists() else python_exe
    task_name = "DolphinHTTPSNAS"
    cmd_str = f'"{runner}" "{app_dir / "server.py"}" --port {port}'

    subprocess.run(
        [
            "schtasks", "/Create",
            "/TN", task_name,
            "/TR", cmd_str,
            "/SC", "ONLOGON",
            "/RL", "LIMITED",
            "/F",
        ],
        check=True,
    )
    print(f"[Windows/TaskScheduler] Registered startup task '{task_name}' (runs silently on logon).")


def install_macos_service(app_dir: Path, python_exe: Path, port: int) -> None:
    agents_dir = Path.home() / "Library" / "LaunchAgents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    plist_file = agents_dir / "com.dolphinnas.server.plist"

    plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://apple.com">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.dolphinnas.server</string>
    <key>ProgramArguments</key>
    <array>
        <string>{python_exe}</string>
        <string>{app_dir / 'server.py'}</string>
        <string>--port</string>
        <string>{port}</string>
    </array>
    <key>WorkingDirectory</key>
    <string>{app_dir}</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
</dict>
</plist>
"""
    plist_file.write_text(plist, encoding="utf-8")
    subprocess.run(["launchctl", "unload", str(plist_file)], capture_output=True)
    subprocess.run(["launchctl", "load", str(plist_file)], check=True)
    print(f"[macOS/launchd] Installed and started LaunchAgent: {plist_file}")


def install_os_service(port: int = 8443) -> None:
    is_frozen = getattr(sys, "frozen", False)
    app_dir = Path(sys.executable).resolve().parent if is_frozen else Path(__file__).resolve().parent
    runner = Path(sys.executable).resolve()
    system = platform.system().lower()

    if system == "linux":
        exec_cmd = f"{runner} --host :: --port {port} --no-browser" if is_frozen else f"{runner} {app_dir / 'server.py'} --host :: --port {port} --no-browser"
        service_dir = Path.home() / ".config" / "systemd" / "user"
        service_dir.mkdir(parents=True, exist_ok=True)
        service_file = service_dir / "dolphin-nas.service"
        unit = (
            "[Unit]\nDescription=Dolphin HTTPS Self-Hosted NAS\nAfter=network-online.target\n\n"
            f"[Service]\nType=simple\nWorkingDirectory={app_dir}\nExecStart={exec_cmd}\n"
            "Restart=always\nRestartSec=1\n"
            "StandardOutput=append:/tmp/dolphin-nas.log\nStandardError=append:/tmp/dolphin-nas.log\n\n"
            "[Install]\nWantedBy=default.target\n"
        )
        service_file.write_text(unit, encoding="utf-8")
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
        subprocess.run(["systemctl", "--user", "enable", "--now", "dolphin-nas.service"], check=True)
        avahi_active = subprocess.run(["systemctl", "is-active", "--quiet", "avahi-daemon"]).returncode == 0
        if not avahi_active:
            subprocess.run(["sudo", "-n", "systemctl", "enable", "--now", "avahi-daemon"], capture_output=True)
        subprocess.run(["loginctl", "enable-linger", os.environ.get("USER", "")], capture_output=True)
        print(f"[Linux/systemd] Installed and started: {service_file}")

    elif system == "windows":
        win_runner = runner.with_name("pythonw.exe") if (not is_frozen and runner.with_name("pythonw.exe").exists()) else runner
        cmd_str = f'"{win_runner}" --port {port}' if is_frozen else f'"{win_runner}" "{app_dir / "server.py"}" --port {port}'
        subprocess.run(
            ["schtasks", "/Create", "/TN", "DolphinHTTPSNAS", "/TR", cmd_str, "/SC", "ONLOGON", "/RL", "LIMITED", "/F"],
            check=True,
        )
        print("[Windows/TaskScheduler] Registered startup task 'DolphinHTTPSNAS'.")

    elif system == "darwin":
        prog_args = [str(runner), "--port", str(port)] if is_frozen else [str(runner), str(app_dir / "server.py"), "--port", str(port)]
        args_xml = "\n        ".join(f"<string>{a}</string>" for a in prog_args)
        agents_dir = Path.home() / "Library" / "LaunchAgents"
        agents_dir.mkdir(parents=True, exist_ok=True)
        plist_file = agents_dir / "com.dolphinnas.server.plist"
        plist = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://apple.com">\n'
            '<plist version="1.0"><dict>\n'
            '    <key>Label</key><string>com.dolphinnas.server</string>\n'
            f'    <key>ProgramArguments</key><array>\n        {args_xml}\n    </array>\n'
            f'    <key>WorkingDirectory</key><string>{app_dir}</string>\n'
            '    <key>RunAtLoad</key><true/><key>KeepAlive</key><true/>\n'
            '</dict></plist>\n'
        )
        plist_file.write_text(plist, encoding="utf-8")
        subprocess.run(["launchctl", "unload", str(plist_file)], capture_output=True)
        subprocess.run(["launchctl", "load", str(plist_file)], check=True)
        print(f"[macOS/launchd] Installed and started: {plist_file}")

_INHIBIT_PROC = None


def start_sleep_inhibitor() -> str:
    """Prevent the host OS from sleeping or hibernating while Dolphin NAS is running."""
    global _INHIBIT_PROC
    system = platform.system().lower()
    try:
        if system == "windows":
            # ES_CONTINUOUS (0x80000000) | ES_SYSTEM_REQUIRED (0x00000001)
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
            return "Windows sleep prevention active (ES_SYSTEM_REQUIRED)"

        if system == "linux":
            if _INHIBIT_PROC is None or _INHIBIT_PROC.poll() is not None:
                _INHIBIT_PROC = subprocess.Popen(
                    [
                        "systemd-inhibit",
                        "--what=sleep:idle",
                        "--who=DolphinNAS",
                        "--why=Serving active HTTPS NAS and WebDAV shares",
                        "sleep",
                        "infinity",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            return "Linux systemd-inhibit sleep/idle lock active"

        if system == "darwin":
            if _INHIBIT_PROC is None or _INHIBIT_PROC.poll() is not None:
                _INHIBIT_PROC = subprocess.Popen(
                    ["caffeinate", "-i", "-s", "-w", str(os.getpid())],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            return "macOS caffeinate sleep lock active"
    except Exception as exc:
        return f"Sleep inhibitor skipped: {exc}"
    return "Sleep inhibitor unsupported on this OS"

_ZC_INSTANCE = None

def start_mdns_alias(custom_name: str, port: int = 8443) -> str:
    """Broadcast Dolphin NAS availability and <custom_name>.local via mDNS/DNS-SD."""
    global _ZC_INSTANCE
    try:
        import socket
        from zeroconf import ServiceInfo, Zeroconf  # type: ignore[import-not-found]
        from tls_setup import get_local_ips

        ips = [ip for ip in get_local_ips() if not ip.startswith("127.")]
        if not ips:
            return "mDNS broadcast skipped: no LAN IPv4 address"

        host_label = socket.gethostname().split(".")[0]
        clean_tag = "".join(ch if ch.isalnum() or ch == "-" else "-" for ch in (custom_name or host_label).lower()).strip("-")
        fqdn = f"{clean_tag}.local."
        service_label = f"DolphinNAS ({custom_name or host_label})"
        packed_ips = [socket.inet_aton(ip) for ip in ips]
        props = {"name": (custom_name or host_label).encode("utf-8"), "path": b"/webdav/"}

        _ZC_INSTANCE = Zeroconf()
        for svc_type in ("_https._tcp.local.", "_webdavs._tcp.local."):
            info = ServiceInfo(
                svc_type,
                f"{service_label}.{svc_type}",
                addresses=packed_ips,
                port=port,
                properties=props,
                server=fqdn,
            )
            _ZC_INSTANCE.register_service(info, allow_name_change=True)
        return f"Broadcasting mDNS discovery '{service_label}' at https://{clean_tag}.local:{port}"
    except Exception as exc:
        return f"mDNS broadcast skipped: {exc}"

def reclaim_stale_port(port: int = 8443) -> str:
    """Terminate any lingering DolphinNAS process holding the target port before binding."""
    my_pid = os.getpid()
    parent_pid = os.getppid()
    system = platform.system().lower()
    killed = []
    try:
        if system == "windows":
            out = subprocess.check_output(["netstat", "-ano", "-p", "TCP"], text=True, stderr=subprocess.DEVNULL)
            for line in out.splitlines():
                if f":{port}" in line and "LISTENING" in line:
                    parts = line.split()
                    pid = int(parts[-1])
                    if pid not in (0, 4, my_pid, parent_pid):
                        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
                        killed.append(pid)
        else:
            out = subprocess.check_output(["lsof", "-t", f"-i:{port}"], text=True, stderr=subprocess.DEVNULL)
            for raw_pid in out.split():
                pid = int(raw_pid.strip())
                if pid not in (my_pid, parent_pid):
                    os.kill(pid, 9)
                    killed.append(pid)
    except Exception:
        pass
    return f"Reclaimed stale port {port} from PIDs {killed}" if killed else f"Port {port} clear"

def install_reboot_cron(port: int = 8443) -> str:
    """Ensure @reboot cron entry exists on Linux/macOS (or ONSTART task on Windows) for power-outage recovery."""
    is_frozen = getattr(sys, "frozen", False)
    app_dir = Path(sys.executable).resolve().parent if is_frozen else Path(__file__).resolve().parent
    runner = Path(sys.executable).resolve()
    system = platform.system().lower()

    if system == "windows":
        cmd = f'"{runner}" --host :: --port {port} --no-browser' if is_frozen else f'"{runner}" "{app_dir / "server.py"}" --host :: --port {port} --no-browser'
        subprocess.run(
            ["schtasks", "/Create", "/TN", "DolphinNAS_BootRecovery", "/TR", cmd, "/SC", "ONSTART", "/RU", "SYSTEM", "/F"],
            capture_output=True,
        )
        return "Windows ONSTART boot recovery task registered"

    exec_cmd = f"{runner} --host :: --port {port} --no-browser" if is_frozen else f"{runner} {app_dir / 'server.py'} --host :: --port {port} --no-browser"
    cron_line = f"@reboot sleep 10 && {exec_cmd} >> /tmp/dolphin-nas.log 2>&1"
    existing = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    lines = [l for l in (existing.stdout or "").splitlines() if "dolphin-nas" not in l and "DolphinNAS" not in l]
    lines.append(cron_line)
    new_cron = "\n".join(lines) + "\n"
    subprocess.run(["crontab", "-"], input=new_cron, text=True, check=True)
    return "Installed @reboot cron job for automatic power-outage recovery"

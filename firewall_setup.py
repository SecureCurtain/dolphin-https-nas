#!/usr/bin/env python3
"""Cross-platform local-subnet firewall configurator (Linux, Windows, macOS)."""

import ctypes
import os
import platform
import shutil
import subprocess
from pathlib import Path


def is_admin() -> bool:
    if os.name == "nt":
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return os.geteuid() == 0


def apply_linux_firewall(port: int) -> None:
    if shutil.which("ufw"):
        cmds = [
            ["ufw", "default", "deny", "incoming"],
            ["ufw", "default", "allow", "outgoing"],
            ["ufw", "allow", "from", "192.168.0.0/16", "to", "any", "port", str(port), "proto", "tcp"],
            ["ufw", "allow", "from", "10.0.0.0/8", "to", "any", "port", str(port), "proto", "tcp"],
            ["ufw", "allow", "from", "172.16.0.0/12", "to", "any", "port", str(port), "proto", "tcp"],
            ["ufw", "--force", "enable"],
        ]
        for cmd in cmds:
            subprocess.run(cmd, check=True)
        print(f"[Linux/UFW] Port {port}/tcp locked down to local RFC1918 subnets.")
        return

    if shutil.which("firewall-cmd"):
        subprocess.run(["firewall-cmd", "--zone=home", f"--add-port={port}/tcp", "--permanent"], check=True)
        subprocess.run(["firewall-cmd", "--reload"], check=True)
        print(f"[Linux/firewalld] Port {port}/tcp added to 'home' zone.")
        return

    if shutil.which("nft"):
        rules = (
            f"table inet dolphin_nas {{\n"
            f"  chain input {{\n"
            f"    type filter hook input priority 0; policy accept;\n"
            f"    tcp dport {port} ip saddr {{ 192.168.0.0/16, 10.0.0.0/8, 172.16.0.0/12 }} accept\n"
            f"    tcp dport {port} drop\n"
            f"  }}\n"
            f"}}\n"
        )
        subprocess.run(["nft", "-f", "-"], input=rules, text=True, check=True)
        print(f"[Linux/nftables] Port {port}/tcp restricted to local LAN subnets.")
        return

    raise RuntimeError("No supported Linux firewall found (install ufw, firewalld, or nftables).")


def apply_windows_firewall(port: int) -> None:
    rule_name = f"DolphinNAS-HTTPS-{port}"
    subprocess.run(
        ["netsh", "advfirewall", "firewall", "delete", "rule", f"name={rule_name}"],
        capture_output=True,
    )
    subprocess.run(
        [
            "netsh", "advfirewall", "firewall", "add", "rule",
            f"name={rule_name}",
            "dir=in",
            "action=allow",
            "protocol=TCP",
            f"localport={port}",
            "remoteip=LocalSubnet",
            "profile=private",
        ],
        check=True,
    )
    print(f"[Windows Firewall] Rule '{rule_name}' created (Private profile, LocalSubnet only).")


def apply_macos_firewall(port: int) -> None:
    anchor_file = Path("/etc/pf.anchors/com.dolphinnas")
    rules = (
        f"block drop in quick proto tcp from any to any port {port}\n"
        f"pass in quick proto tcp from {{ 192.168.0.0/16, 10.0.0.0/8, 172.16.0.0/12 }} to any port {port}\n"
    )
    anchor_file.write_text(rules, encoding="utf-8")

    pf_conf = Path("/etc/pf.conf")
    conf_text = pf_conf.read_text(encoding="utf-8")
    anchor_line = 'anchor "com.dolphinnas"\nload anchor "com.dolphinnas" from "/etc/pf.anchors/com.dolphinnas"'
    if "com.dolphinnas" not in conf_text:
        pf_conf.write_text(f"{conf_text.rstrip()}\n{anchor_line}\n", encoding="utf-8")

    subprocess.run(["pfctl", "-ef", "/etc/pf.conf"], capture_output=True)
    print(f"[macOS/pf] Port {port}/tcp restricted to local LAN subnets.")


def configure_os_firewall(port: int = 8443) -> None:
    if not is_admin():
        raise PermissionError("Administrator / sudo privileges are required to configure the OS firewall.")

    system = platform.system().lower()
    if system == "linux":
        apply_linux_firewall(port)
    elif system == "windows":
        apply_windows_firewall(port)
    elif system == "darwin":
        apply_macos_firewall(port)
    else:
        raise NotImplementedError(f"Unsupported OS: {system}")


if __name__ == "__main__":
    configure_os_firewall(8443)

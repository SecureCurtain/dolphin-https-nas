#!/usr/bin/env python3
"""Cross-platform self-signed TLS certificate generator."""

import ipaddress
import os
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def get_local_lan_ips() -> List[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Detect local LAN IP addresses across Linux, Windows, and macOS."""
    detected = {
        ipaddress.ip_address("127.0.0.1"),
        ipaddress.ip_address("::1"),
    }

    # Primary outbound interface IP detection (works offline on LAN)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            detected.add(ipaddress.ip_address(sock.getsockname()[0]))
    except OSError:
        pass

    # Hostname resolution across all local interfaces
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None):
            raw_ip = info[4][0].split("%")[0]
            addr = ipaddress.ip_address(raw_ip)
            if addr.is_private or addr.is_loopback:
                detected.add(addr)
    except (OSError, ValueError):
        pass

    return list(detected)


def ensure_certs(cert_dir: str = "certs") -> tuple[Path, Path]:
    """Ensure 4096-bit RSA TLS certificates exist; generate if missing."""
    base_dir = Path(cert_dir)
    cert_path = base_dir / "cert.pem"
    key_path = base_dir / "key.pem"

    if cert_path.exists() and key_path.exists():
        return cert_path, key_path

    base_dir.mkdir(parents=True, exist_ok=True)

    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=4096,
    )

    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, "DolphinNAS"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Self-Hosted Local NAS"),
        ]
    )

    san_entries: list[x509.GeneralName] = [
        x509.DNSName("localhost"),
        x509.DNSName(socket.gethostname()),
    ]
    for ip_obj in get_local_lan_ips():
        san_entries.append(x509.IPAddress(ip_obj))

    now = datetime.now(timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=3650))
        .add_extension(
            x509.SubjectAlternativeName(san_entries),
            critical=False,
        )
        .add_extension(
            x509.BasicConstraints(ca=True, path_length=None),
            critical=True,
        )
        .sign(private_key=private_key, algorithm=hashes.SHA384())
    )

    key_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    cert_bytes = certificate.public_bytes(serialization.Encoding.PEM)

    key_path.write_bytes(key_bytes)
    cert_path.write_bytes(cert_bytes)

    if os.name != "nt":
        os.chmod(key_path, 0o600)

    return cert_path, key_path


if __name__ == "__main__":
    cert_file, key_file = ensure_certs("certs")
    print(f"TLS ready: {cert_file} and {key_file}")

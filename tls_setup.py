import datetime
import ipaddress
import socket
import os
import subprocess
import sys
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def get_local_ips() -> list[str]:
    ips = {"127.0.0.1"}
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None):
            addr = info[4][0]
            if ":" not in addr:
                ips.add(addr)
    except Exception:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ips.add(s.getsockname()[0])
    except Exception:
        pass
    return sorted(ips)


def get_local_dns_names() -> list[str]:
    names = {"localhost"}
    try:
        raw_host = socket.gethostname().split(".")[0].strip().lower()
        if raw_host:
            names.add(raw_host)
            names.add(f"{raw_host}.local")
    except Exception:
        pass
    return sorted(names)


def _cert_matches_network(cert_file: Path, expected_ips: list[str], expected_dns: list[str]) -> bool:
    """Return True only if existing cert is valid and contains all current LAN IPs & .local names."""
    try:
        cert = x509.load_pem_x509_certificate(cert_file.read_bytes())
        now = datetime.datetime.now(datetime.timezone.utc)
        if cert.not_valid_after_utc <= now + datetime.timedelta(days=7):
            return False
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        cert_ips = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
        cert_dns = {d.lower() for d in san.get_values_for_type(x509.DNSName)}
        return set(expected_ips).issubset(cert_ips) and set(expected_dns).issubset(cert_dns)
    except Exception:
        return False


def ensure_certs(cert_dir: str = "certs") -> tuple[Path, Path]:
    """Generate or auto-refresh a 4096-bit RSA TLS cert whenever LAN IPs or .local names change."""
    cdir = Path(cert_dir)
    cdir.mkdir(parents=True, exist_ok=True)
    cert_file = cdir / "cert.pem"
    key_file = cdir / "key.pem"

    current_ips = get_local_ips()
    current_dns = get_local_dns_names()

    if cert_file.exists() and key_file.exists() and _cert_matches_network(cert_file, current_ips, current_dns):
        return cert_file, key_file

    key = rsa.generate_private_key(public_exponent=65537, key_size=4096)
    primary_dns = next((d for d in current_dns if d.endswith(".local")), "localhost")

    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "US"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Dolphin Self-Hosted NAS"),
        x509.NameAttribute(NameOID.COMMON_NAME, primary_dns),
    ])

    san_entries: list[x509.GeneralName] = [x509.DNSName(d) for d in current_dns]
    for ip_str in current_ips:
        san_entries.append(x509.IPAddress(ipaddress.ip_address(ip_str)))

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )

    key_file.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_file, key_file

def install_trusted_cert(cert_file: Path) -> tuple[bool, str]:
    """Import cert.pem into the OS Trusted Root store for green-padlock HTTPS & WebDAV."""
    cpath = str(cert_file.resolve())
    try:
        if os.name == "nt":
            res = subprocess.run(
                ["certutil", "-addstore", "-f", "Root", cpath],
                capture_output=True,
                text=True,
                check=False,
            )
            ok = res.returncode == 0
            return ok, (res.stdout or res.stderr).strip()

        if sys.platform == "darwin":
            res = subprocess.run(
                [
                    "security", "add-trusted-cert", "-d", "-r", "trustRoot",
                    "-k", "/Library/Keychains/System.keychain", cpath,
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            return res.returncode == 0, (res.stdout or res.stderr).strip()

        # Linux: Arch (trust anchor) or Debian/Ubuntu (update-ca-certificates)
        if Path("/usr/bin/trust").exists() or Path("/bin/trust").exists():
            res = subprocess.run(["trust", "anchor", "--store", cpath], capture_output=True, text=True, check=False)
            return res.returncode == 0, (res.stdout or res.stderr).strip()

        ca_dir = Path("/usr/local/share/ca-certificates")
        if ca_dir.exists():
            dest = ca_dir / "dolphin-nas.crt"
            dest.write_bytes(cert_file.read_bytes())
            res = subprocess.run(["update-ca-certificates"], capture_output=True, text=True, check=False)
            return res.returncode == 0, (res.stdout or res.stderr).strip()

        return False, "No supported system trust tool found"
    except Exception as exc:
        return False, str(exc)

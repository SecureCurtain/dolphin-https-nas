import datetime
import ipaddress
import os
import socket
import subprocess
import sys
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec    
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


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


def _ensure_root_ca(cdir: Path) -> tuple[x509.Certificate, ec.EllipticCurvePrivateKey, Path]:
    """Create or load the persistent 10-year Local Root CA (rootCA.pem)."""
    ca_cert_file = cdir / "rootCA.pem"
    ca_key_file = cdir / "rootCA.key"
    now = datetime.datetime.now(datetime.timezone.utc)

    if ca_cert_file.exists() and ca_key_file.exists():
        try:
            ca_cert = x509.load_pem_x509_certificate(ca_cert_file.read_bytes())
            ca_key = serialization.load_pem_private_key(ca_key_file.read_bytes(), password=None)
            if ca_cert.not_valid_after_utc > now + datetime.timedelta(days=30):
                return ca_cert, ca_key, ca_cert_file
        except Exception:
            pass

    ca_key = ec.generate_private_key(ec.SECP256R1())
    host_label = socket.gethostname() or "local"
    uid = os.urandom(3).hex().upper()
    ca_subject = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "US"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Dolphin Self-Hosted NAS"),
        x509.NameAttribute(NameOID.COMMON_NAME, f"Dolphin NAS Local Root CA ({host_label}-{uid})"),
    ])


    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_subject)
        .issuer_name(ca_subject)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(ca_key, hashes.SHA256())
    )
    ca_key_file.write_bytes(
        ca_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    ca_cert_file.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
    return ca_cert, ca_key, ca_cert_file


def _cert_matches_network(
    cert_file: Path,
    ca_cert: x509.Certificate,
    expected_ips: list[str],
    expected_dns: list[str],
) -> bool:
    """Return True only if leaf cert is CA-signed, ca=False, valid, and matches LAN SANs."""
    try:
        cert = x509.load_pem_x509_certificate(cert_file.read_bytes())
        now = datetime.datetime.now(datetime.timezone.utc)
        if cert.not_valid_after_utc <= now + datetime.timedelta(days=7):
            return False
        if cert.issuer != ca_cert.subject:
            return False
        bc = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
        if bc.ca:
            return False
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        cert_ips = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
        cert_dns = {d.lower() for d in san.get_values_for_type(x509.DNSName)}
        return set(expected_ips).issubset(cert_ips) and set(expected_dns).issubset(cert_dns)
    except Exception:
        return False


def ensure_certs(cert_dir: str = "certs", custom_name: str = "") -> tuple[Path, Path]:
    """Maintain a 2-Tier Local PKI: persistent Root CA + CA-signed leaf server cert."""
    cdir = Path(cert_dir)
    cdir.mkdir(parents=True, exist_ok=True)
    ca_cert, ca_key, _ = _ensure_root_ca(cdir)

    cert_file = cdir / "cert.pem"
    key_file = cdir / "key.pem"
    current_ips = get_local_ips()
    current_dns = get_local_dns_names()
    if custom_name:
        clean_tag = "".join(ch if ch.isalnum() or ch == "-" else "-" for ch in custom_name.lower()).strip("-")
        if clean_tag:
            for alias in (clean_tag, f"{clean_tag}.local"):
                if alias not in current_dns:
                    current_dns.append(alias)


    if cert_file.exists() and key_file.exists() and _cert_matches_network(cert_file, ca_cert, current_ips, current_dns):
        return cert_file, key_file

    key = ec.generate_private_key(ec.SECP256R1())

    primary_dns = next((d for d in current_dns if d.endswith(".local")), "localhost")

    subject = x509.Name([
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
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(ca_key, hashes.SHA256())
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
    """Import rootCA.pem (never the leaf cert) into the OS Trusted Root store."""
    ca_file = cert_file.parent / "rootCA.pem"
    target = ca_file if ca_file.exists() else cert_file
    cpath = str(target.resolve())
    try:
        if os.name == "nt":
            res = subprocess.run(
                ["certutil", "-addstore", "-f", "Root", cpath],
                capture_output=True,
                text=True,
                check=False,
            )
            return res.returncode == 0, (res.stdout or res.stderr).strip()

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

        if Path("/usr/bin/trust").exists() or Path("/bin/trust").exists():
            res = subprocess.run(["trust", "anchor", "--store", cpath], capture_output=True, text=True, check=False)
            return res.returncode == 0, (res.stdout or res.stderr).strip()

        ca_dir = Path("/usr/local/share/ca-certificates")
        if ca_dir.exists():
            dest = ca_dir / "dolphin-nas-rootCA.crt"
            dest.write_bytes(target.read_bytes())
            res = subprocess.run(["update-ca-certificates"], capture_output=True, text=True, check=False)
            return res.returncode == 0, (res.stdout or res.stderr).strip()

        return False, "No supported system trust tool found"
    except Exception as exc:
        return False, str(exc)

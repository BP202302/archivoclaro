"""Detección de IPv4 local y TLS del cliente de archivos de laboratorio."""
from __future__ import annotations

import hashlib
import ipaddress
import json
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import os
import time
from urllib.request import build_opener, ProxyHandler, HTTPSHandler
from urllib.error import URLError

PRIVATE_NETWORKS = tuple(ipaddress.IPv4Network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"
))


def validate_ip(value):
    try:
        ip = ipaddress.IPv4Address(value)
    except ValueError:
        raise ValueError("Indica una dirección IPv4, por ejemplo 192.168.1.25.") from None
    if not any(ip in network for network in PRIVATE_NETWORKS):
        raise ValueError("El modo LAN solo admite direcciones IPv4 privadas; no una IP pública, localhost ni 0.0.0.0.")
    return str(ip)


def local_address(value):
    address = validate_ip(value)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((address, 0))
        except OSError:
            raise ValueError(f"{address} no pertenece a una interfaz IPv4 disponible en esta máquina.") from None
    return address


def candidates():
    found = set()
    try:
        output = subprocess.check_output(["ip", "-j", "-4", "addr", "show", "up"], text=True, timeout=5)
        for item in json.loads(output):
            if item["ifname"].startswith(("lo", "docker", "br-", "veth")):
                continue
            for address in item.get("addr_info", []):
                found.add(address["local"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        pass
    try:
        found.update(a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    valid = []
    for value in sorted(found):
        try:
            valid.append(local_address(value))
        except ValueError:
            pass
    return valid


def detect_ip():
    # UDP connect selecciona la ruta del sistema sin enviar datos.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 9))
            return local_address(sock.getsockname()[0])
    except (OSError, ValueError):
        pass
    addresses = candidates()
    if len(addresses) == 1:
        return addresses[0]
    raise RuntimeError("No se pudo seleccionar una IPv4 privada de forma inequívoca. Revisa 'ip -br -4 addr' (Windows: ipconfig) y usa --lan-ip. Candidatas: " + (", ".join(addresses) or "ninguna"))


def ensure_certificate(state, address):
    address = local_address(address)
    directory = Path(state) / "lan-tls" / address
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    cert, key = directory / "cert.pem", directory / "key.pem"
    try:
        if cert.is_file() and key.is_file():
            try:
                subprocess.run(["openssl", "x509", "-in", str(cert), "-checkend", "3600", "-noout"],
                               check=True, capture_output=True, timeout=10)
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.load_cert_chain(cert, key)
                return cert
            except (OSError, subprocess.SubprocessError):
                pass
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            new_cert, new_key = Path(tmp) / "cert.pem", Path(tmp) / "key.pem"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-sha256", "-nodes",
                            "-days", "30", "-subj", f"/CN={address}", "-addext", f"subjectAltName=IP:{address}",
                            "-addext", "basicConstraints=critical,CA:FALSE",
                            "-addext", "keyUsage=critical,digitalSignature,keyEncipherment",
                            "-addext", "extendedKeyUsage=serverAuth",
                            "-keyout", str(new_key), "-out", str(new_cert)],
                           check=True, capture_output=True, timeout=30)
            os.chmod(new_key, 0o600)
            os.replace(new_key, key)
            os.replace(new_cert, cert)
    except FileNotFoundError:
        raise RuntimeError("Falta OpenSSL para HTTPS. En Ubuntu: sudo apt install openssl. El modo local sigue disponible.") from None
    except subprocess.SubprocessError as exc:
        raise RuntimeError(f"No se pudo generar el certificado HTTPS: {exc}") from None
    return cert


def fingerprint(cert):
    digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(cert).read_text(encoding="ascii"))).hexdigest().upper()
    return ":".join(digest[i:i+2] for i in range(0, len(digest), 2))


def wait_lan(address, web_port, sftp_port, cert, seconds=60):
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context(cafile=str(cert))))
    deadline = time.monotonic() + seconds
    last = None
    while time.monotonic() < deadline:
        try:
            with opener.open(f"https://{address}:{web_port}/web/client", timeout=3) as response:
                if response.status != 200:
                    raise RuntimeError("El cliente web no respondió correctamente.")
            with socket.create_connection((address, sftp_port), timeout=3) as connection:
                if connection.recv(128).startswith(b"SSH-"):
                    return
        except (OSError, URLError, RuntimeError) as exc:
            last = exc
        time.sleep(0.5)
    raise RuntimeError(f"No respondió el acceso LAN por HTTPS y SFTP: {last}. Revisa los puertos y los registros.")

#!/usr/bin/env python3
"""Prueba de LAN sobre una IP real y cambio de IP en un runner Ubuntu desechable."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, ProxyHandler, HTTPSHandler, Request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from archivoclaro.network import detect_ip, fingerprint

WEB_PORT, SFTP_PORT, LAN_PORT, PANEL_PORT = 18081, 12023, 18443, 18766
ALT_IP = "10.254.253.127"


def assert_closed(ip, port):
    try:
        with socket.create_connection((ip, port), timeout=2):
            raise AssertionError(f"Puerto no autorizado accesible: {ip}:{port}")
    except OSError:
        pass


def request(opener, url, data=None, auth=None):
    headers = {}
    if data is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode()
    if auth:
        headers["Authorization"] = auth
    with opener.open(Request(url, data=data, headers=headers), timeout=10) as response:
        return response.status, response.read()


def run():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Ejecutar únicamente en el runner desechable de GitHub Actions.")
    ip = detect_ip()
    assert ip != ALT_IP
    with tempfile.TemporaryDirectory(prefix="ac-lan-") as tmp:
        clone = Path(tmp) / "clone"
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        subprocess.run(["git", "clone", "--no-hardlinks", "--no-checkout", str(ROOT), str(clone)], check=True)
        subprocess.run(["git", "-C", str(clone), "checkout", "--detach", sha], check=True)
        # Credencial aleatoria solo en el contenedor temporal de la prueba, nunca en Git.
        password = secrets.token_urlsafe(32)
        config = clone / "compose.yaml"
        config.write_text(config.read_text().replace(
            "      SFTPGO_DATA_PROVIDER__USERS_BASE_DIR: /srv/sftpgo/data",
            '      SFTPGO_DATA_PROVIDER__USERS_BASE_DIR: /srv/sftpgo/data\n'
            '      SFTPGO_DATA_PROVIDER__CREATE_DEFAULT_ADMIN: "true"\n'
            '      SFTPGO_DEFAULT_ADMIN_USERNAME: ci-admin\n'
            '      SFTPGO_DEFAULT_ADMIN_PASSWORD: "${AC_TEST_ADMIN_PASSWORD:?}"'
        ))
        env = dict(os.environ, AC_TEST_ADMIN_PASSWORD=password)
        args = ["--port", str(PANEL_PORT), "--web-port", str(WEB_PORT),
                "--sftp-port", str(SFTP_PORT), "--lan-port", str(LAN_PORT), "--no-browser"]
        alias = False
        panel = None
        try:
            def launch(*action):
                return subprocess.run([sys.executable, "servidor_compartido.py", *action, *args],
                                      cwd=clone, env=env, check=True, timeout=360)
            def check_lan(address):
                cert = clone / ".servidor" / "state" / "lan-tls" / address / "cert.pem"
                opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context(cafile=str(cert))))
                base = f"https://{address}:{LAN_PORT}"
                code, html = request(opener, base + "/web/client")
                assert code == 200 and html
                for path in ("/web/admin", "/api/v2/token"):
                    try:
                        code, body = request(opener, base + path)
                        raise AssertionError(f"Ruta administrativa disponible: {path} (HTTP {code})")
                    except HTTPError as exc:
                        assert exc.code in (403, 404, 405), (path, exc.code)
                assert_closed(address, WEB_PORT)
                assert_closed(address, PANEL_PORT)
                return fingerprint(cert)
            launch("iniciar", "--lan", "--solo-servidor")
            first = check_lan(ip)
            print("OK: HTTPS con certificado verificado y rutas administrativas aisladas.", flush=True)

            opener = build_opener(ProxyHandler({}))
            base = f"http://127.0.0.1:{WEB_PORT}"
            basic = "Basic " + base64.b64encode(("ci-admin:" + password).encode()).decode()
            token = json.loads(request(opener, base + "/api/v2/token", auth=basic)[1])["access_token"]
            key = Path(tmp) / "id_ed25519"
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
            user = {"username": "aula", "status": 1, "home_dir": "/srv/sftpgo/data/aula",
                    "public_keys": [key.with_suffix(".pub").read_text().strip()],
                    "permissions": {"/": ["list", "upload", "download"]}, "filesystem": {"provider": 0}}
            request(opener, base + "/api/v2/users", user, "Bearer " + token)

            def transfer(address, commands):
                known = Path(tmp) / "known_hosts"
                scanned = subprocess.run(["ssh-keyscan", "-T", "5", "-t", "ed25519", "-p", str(SFTP_PORT), address],
                                         capture_output=True, text=True, check=True, timeout=12)
                known.write_text(scanned.stdout)
                subprocess.run(["sftp", "-q", "-b", "-", "-P", str(SFTP_PORT), "-i", str(key),
                                "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
                                "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={known}",
                                "aula@" + address], input=commands, text=True, check=True, timeout=30)
            sample = Path(tmp) / "archivo.txt"
            sample.write_text("Prueba real de SFTP desde IP privada.\n")
            transfer(ip, f'put "{sample}" archivo.txt\n')
            assert (clone / ".servidor/data/data/aula/archivo.txt").read_bytes() == sample.read_bytes()
            print("OK: transferencia SFTP autenticada sobre la IP del equipo.", flush=True)

            subprocess.run(["sudo", "ip", "addr", "add", ALT_IP + "/32", "dev", "lo"], check=True)
            alias = True
            launch("iniciar", "--lan-ip", ALT_IP, "--solo-servidor")
            second = check_lan(ALT_IP)
            assert first != second
            assert_closed(ip, LAN_PORT)
            assert_closed(ip, SFTP_PORT)
            retrieved = Path(tmp) / "descargado.txt"
            transfer(ALT_IP, f'get archivo.txt "{retrieved}"\n')
            assert retrieved.read_bytes() == sample.read_bytes()
            print("OK: cambio de IP, certificado nuevo, enlace anterior cerrado, usuario y archivo conservados.", flush=True)

            # También se verifica que el panel real sigue siendo exclusivamente local.
            import time
            panel = subprocess.Popen([sys.executable, "servidor_compartido.py", "panel", "--lan-ip", ALT_IP, *args],
                                     cwd=clone, env=env, start_new_session=True)
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if panel.poll() is not None:
                    raise RuntimeError("El panel terminó antes de responder.")
                try:
                    result = json.loads(request(opener, f"http://127.0.0.1:{PANEL_PORT}/api/state")[1])
                    if result["status"] == "ready":
                        break
                except (OSError, URLError):
                    pass
                time.sleep(.3)
            else:
                raise RuntimeError("El panel no respondió.")
            assert result["server_info"]["lan_url"] == f"https://{ALT_IP}:{LAN_PORT}/web/client"
            assert_closed(ALT_IP, PANEL_PORT)
            import signal
            os.killpg(panel.pid, signal.SIGTERM)
            panel.wait(timeout=15)
            panel = None
            launch("iniciar", "--solo-servidor")
            assert_closed(ALT_IP, LAN_PORT)
            assert_closed(ALT_IP, SFTP_PORT)
            assert_closed(ip, LAN_PORT)
            print("OK: regreso al modo local sin publicar puertos LAN.", flush=True)
        finally:
            if panel is not None:
                import signal
                try:
                    os.killpg(panel.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                panel.wait(timeout=15)
            try:
                subprocess.run([sys.executable, "servidor_compartido.py", "detener", *args],
                               cwd=clone, env=env, check=True, timeout=120)
            finally:
                if alias:
                    subprocess.run(["sudo", "ip", "addr", "del", ALT_IP + "/32", "dev", "lo"], check=True)


if __name__ == "__main__":
    run()

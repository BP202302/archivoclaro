#!/usr/bin/env python3
"""Prueba de extremo a extremo con SFTPGo real y datos temporales.

Requiere Docker Compose v2, OpenSSH y los puertos locales 8080, 2022 y 8765 libres.
No utiliza ni modifica la carpeta .servidor del proyecto.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
SFTP_HTTP = "http://127.0.0.1:8080"
PANEL = "http://127.0.0.1:8765"


def request(url, data=None, headers=None, json_response=True):
    headers = dict(headers or {})
    if data is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode()
    req = Request(url, data=data, headers=headers)
    with urlopen(req, timeout=10) as response:
        body = response.read()
    return json.loads(body) if json_response else body


def wait_until(fn, label, seconds=60):
    deadline = time.monotonic() + seconds
    last = None
    while time.monotonic() < deadline:
        try:
            value = fn()
            if value:
                return value
        except (URLError, OSError, ValueError) as exc:
            last = exc
        time.sleep(0.5)
    raise RuntimeError(f"No se completó {label}: {last}")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    if not hasattr(os, "getuid") or os.getuid() == 0:
        raise RuntimeError("Ejecutar como usuario Linux normal con Docker y OpenSSH.")
    with tempfile.TemporaryDirectory(prefix="ac-integracion-") as directory:
        lab = Path(directory)
        home = lab / ".servidor" / "data" / "data" / "aula"
        for p in (home, lab / ".servidor" / "data" / "backups", lab / ".servidor" / "state"):
            p.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "compose.yaml", lab / "compose.yaml")
        (lab / "compose.test.yaml").write_text(
            'services:\n  sftpgo:\n    environment:\n'
            '      SFTPGO_DATA_PROVIDER__CREATE_DEFAULT_ADMIN: "true"\n'
            '      SFTPGO_DEFAULT_ADMIN_USERNAME: ci-admin\n'
            '      SFTPGO_DEFAULT_ADMIN_PASSWORD: "${AC_TEST_ADMIN_PASSWORD:?}"\n',
            encoding="utf-8",
        )
        password = secrets.token_urlsafe(32)
        env = dict(os.environ, ARCHIVOCLARO_UID=str(os.getuid()),
                   ARCHIVOCLARO_GID=str(os.getgid()), AC_TEST_ADMIN_PASSWORD=password)
        project = "ac-test-" + secrets.token_hex(4)
        command = ["docker", "compose", "-p", project, "-f", str(lab / "compose.yaml"),
                   "-f", str(lab / "compose.test.yaml")]

        def compose(*args, check=True):
            return subprocess.run(command + list(args), cwd=lab, env=env, check=check, timeout=240)

        app = None
        try:
            compose("config", "--quiet")
            compose("up", "-d")
            wait_until(lambda: request(SFTP_HTTP + "/web/admin", json_response=False), "WebAdmin")
            auth = base64.b64encode(("ci-admin:" + password).encode()).decode()
            token = request(SFTP_HTTP + "/api/v2/token", headers={"Authorization": "Basic " + auth})["access_token"]
            key = lab / "id_ed25519"
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
            user = {"username": "aula", "status": 1, "home_dir": "/srv/sftpgo/data/aula",
                    "public_keys": [key.with_suffix(".pub").read_text().strip()],
                    "permissions": {"/": ["list", "upload", "download"]},
                    "filesystem": {"provider": 0}}
            request(SFTP_HTTP + "/api/v2/users", user, {"Authorization": "Bearer " + token})
            print("OK: SFTPGo iniciado y usuario creado por API.", flush=True)

            def host_key():
                result = subprocess.run(["ssh-keyscan", "-T", "3", "-t", "ed25519", "-p", "2022", "127.0.0.1"],
                                        capture_output=True, text=True, timeout=6)
                return result.stdout if result.returncode == 0 else None

            # Laboratorio efímero en loopback: la clave pertenece a nuestro contenedor.
            known = lab / "known_hosts"
            known.write_text(wait_until(host_key, "clave SSH"), encoding="utf-8")
            def sftp(commands):
                subprocess.run(["sftp", "-q", "-b", "-", "-P", "2022", "-i", str(key),
                                "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
                                "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={known}",
                                "aula@127.0.0.1"], input=commands, text=True, check=True, timeout=30)

            sample = lab / "ejemplo.txt"
            content = b"ArchivoClaro: transferencia SFTP real de prueba.\n" * 100
            sample.write_bytes(content)
            sftp(f'put "{sample}" original.txt\nput "{sample}" copia.txt\nget copia.txt "{lab / "descargado.txt"}"\n')
            require((lab / "descargado.txt").read_bytes() == content, "La descarga no coincide")
            require((home / "original.txt").read_bytes() == content and
                    (home / "copia.txt").read_bytes() == content, "No comparten almacenamiento")
            print("OK: dos archivos subidos y uno descargado mediante SFTP.", flush=True)

            app = subprocess.Popen([sys.executable, str(ROOT / "app.py"), "--folder", str(home), "--no-browser"], cwd=ROOT)
            def state():
                return request(PANEL + "/api/state")
            def ready():
                value = state()
                if value["status"] == "error":
                    raise RuntimeError(value["error"])
                return value if value["status"] == "ready" else None

            first = wait_until(ready, "análisis inicial")
            scan = first["scan"]
            require(Path(scan["root"]).resolve() == home.resolve(), "Carpeta de análisis incorrecta")
            require(scan["duplicate_groups"] == 1 and scan["duplicate_files"] == 1, "Conteo de duplicados incorrecto")
            group = scan["groups"][0]
            require(group["size"] == len(content), "Tamaño incorrecto")
            require({f["relative_path"] for f in group["files"]} == {"original.txt", "copia.txt"}, "Archivos incorrectos")
            csv = request(PANEL + "/api/export.csv", json_response=False)
            require(b"original.txt" in csv and b"copia.txt" in csv, "CSV incorrecto")
            print("OK: ArchivoClaro detectó las copias transferidas y exportó el CSV.", flush=True)

            headers = {"X-ArchivoClaro-Token": first["token"]}
            copy_id = next(f["id"] for f in group["files"] if f["relative_path"] == "copia.txt")
            request(PANEL + "/api/quarantine", {"scan_id": scan["id"], "file_ids": [copy_id]}, headers)
            after = wait_until(ready, "cuarentena")
            require(after["scan"]["duplicate_groups"] == 0, "No se actualizó el análisis")
            require((home / "original.txt").read_bytes() == content and not (home / "copia.txt").exists(),
                    "La cuarentena no conservó correctamente los archivos")
            operation = next(item for item in after["history"] if item["status"] == "quarantined")
            request(PANEL + "/api/restore", {"root": scan["root"], "operation_id": operation["id"]}, headers)
            restored = wait_until(ready, "restauración")
            require(restored["scan"]["duplicate_groups"] == 1, "No se restauró el grupo")
            sftp(f'get copia.txt "{lab / "restaurado.txt"}"\n')
            require((lab / "restaurado.txt").read_bytes() == content, "La copia restaurada no coincide")
            print("OK: cuarentena, restauración y nueva descarga SFTP.", flush=True)
        finally:
            if app is not None:
                app.terminate()
                try:
                    app.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    app.kill()
                    app.wait()
            # Nunca eliminar datos del usuario: este proyecto y directorio son efímeros.
            compose("down", check=False)
    print("Integración SFTPGo + ArchivoClaro: verificación completa.", flush=True)


if __name__ == "__main__":
    main()

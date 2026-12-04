#!/usr/bin/env python3
"""Arranque, diagnóstico y configuración del servidor local de archivos."""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parent
DATA = ROOT / ".servidor" / "data"
STATE = ROOT / ".servidor" / "state"
SHARED = DATA / "data" / "aula"
COMPOSE = ["docker", "compose", "-p", "archivoclaro-sftpgo", "-f", str(ROOT / "compose.yaml")]
HTTP = build_opener(ProxyHandler({}))


def prepare():
    (ROOT / ".servidor").mkdir(mode=0o700, exist_ok=True)
    for path in (SHARED, DATA / "backups", STATE):
        path.mkdir(parents=True, exist_ok=True)


def port(value):
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("El puerto debe ser un número.") from None
    if not 1024 <= number <= 65535:
        raise argparse.ArgumentTypeError("El puerto debe estar entre 1024 y 65535.")
    return number


def available(number):
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", number))
        except OSError:
            return False
        return True


def preflight(env):
    if sys.version_info < (3, 10):
        raise RuntimeError("Se requiere Python 3.10 o posterior.")
    if hasattr(os, "getuid") and os.getuid() == 0:
        raise RuntimeError("No ejecutes ArchivoClaro como root. Usa un usuario normal autorizado para Docker.")
    try:
        subprocess.run(["docker", "compose", "version"], check=True, env=env, timeout=20)
        # No aceptar un Docker remoto: los archivos del laboratorio deben estar en este equipo.
        endpoint = env.get("DOCKER_HOST") if not env.get("DOCKER_CONTEXT") else None
        if not endpoint:
            endpoint = subprocess.check_output(
                ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                text=True, env=env, timeout=20).strip()
        if not endpoint.startswith(("unix://", "npipe://")):
            raise RuntimeError("Usa un contexto Docker local (socket Unix o named pipe), no un servidor remoto.")
        subprocess.run(["docker", "info", "--format", "Docker Engine {{.ServerVersion}}"], check=True, env=env, timeout=30)
    except FileNotFoundError:
        raise RuntimeError("Docker no está instalado. Consulta docs/SERVIDOR_SFTPGO.md.") from None
    except subprocess.CalledProcessError:
        raise RuntimeError("Docker o Compose no responde. Abre Docker Desktop o inicia el servicio Docker; comprueba también permisos con docker info.") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError("Docker no respondió. Comprueba que el motor esté iniciado.") from None


def await_server(web_port, sftp_port, seconds=60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            with HTTP.open(f"http://127.0.0.1:{web_port}/web/admin", timeout=2) as response:
                if response.status != 200:
                    continue
            with socket.create_connection(("127.0.0.1", sftp_port), timeout=2) as connection:
                if connection.recv(128).startswith(b"SSH-"):
                    return
        except (OSError, URLError, TimeoutError):
            pass
        time.sleep(0.5)
    raise RuntimeError("SFTPGo no respondió en ambos puertos. Consulta los registros con la opción registros.")


def api(base, path, data=None, authorization=None):
    headers = {}
    if authorization:
        headers["Authorization"] = authorization
    if data is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode()
    with HTTP.open(Request(base + path, data=data, headers=headers), timeout=10) as response:
        body = response.read()
        return json.loads(body) if body else None


def configure(web_port):
    if not sys.stdin.isatty():
        raise RuntimeError("La configuración necesita una terminal interactiva.")
    base = f"http://127.0.0.1:{web_port}"
    print("Crea primero el administrador en " + base + "/web/admin si todavía no existe.")
    username = input("Usuario administrador de SFTPGo: ").strip()
    password = getpass.getpass("Contraseña del administrador: ")
    auth = "Basic " + base64.b64encode((username + ":" + password).encode()).decode()
    try:
        token = api(base, "/api/v2/token", authorization=auth)["access_token"]
    except HTTPError as exc:
        raise RuntimeError(f"No se pudo autenticar al administrador (HTTP {exc.code}).") from None
    bearer = "Bearer " + token
    try:
        existing = api(base, "/api/v2/users/aula", authorization=bearer)
    except HTTPError as exc:
        if exc.code != 404:
            raise RuntimeError(f"No se pudo consultar el usuario (HTTP {exc.code}).") from None
        existing = None
    if existing is not None:
        if existing.get("home_dir") != "/srv/sftpgo/data/aula":
            raise RuntimeError("El usuario aula ya existe con otro directorio. Revisa su configuración en WebAdmin.")
        print("El usuario aula ya existe. No se ha cambiado su contraseña.")
        return
    new_password = getpass.getpass("Contraseña nueva del usuario aula (12 caracteres o más): ")
    if len(new_password) < 12 or new_password != getpass.getpass("Repite la contraseña: "):
        raise RuntimeError("Las contraseñas no coinciden o son demasiado cortas.")
    user = {"username": "aula", "status": 1, "password": new_password,
            "home_dir": "/srv/sftpgo/data/aula", "permissions": {"/": ["list", "upload", "download"]},
            "filesystem": {"provider": 0}}
    try:
        api(base, "/api/v2/users", user, authorization=bearer)
    except HTTPError as exc:
        raise RuntimeError(f"No se pudo crear el usuario aula (HTTP {exc.code}). Revisa WebAdmin.") from None
    print("Usuario aula creado. Abre " + base + "/web/client e inicia sesión.")


def examples():
    prepare()
    sample = b"ArchivoClaro: documento ficticio de prueba.\n" * 100
    created = 0
    for filename in ("ejemplo-original.txt", "ejemplo-copia.txt"):
        try:
            with (SHARED / filename).open("xb") as handle:
                handle.write(sample)
            created += 1
        except FileExistsError:
            pass
    print(f"Archivos de ejemplo creados: {created}. No se reemplazó ningún archivo. Carpeta: {SHARED}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["iniciar", "detener", "estado", "panel", "diagnostico", "configurar", "ejemplos", "registros"], nargs="?", default="iniciar")
    parser.add_argument("--no-browser", action="store_true", help="no abrir navegador; útil en Ubuntu Server")
    parser.add_argument("--solo-servidor", action="store_true", help="iniciar SFTPGo sin abrir ArchivoClaro")
    parser.add_argument("--port", type=port, default=8765, help="puerto de ArchivoClaro")
    parser.add_argument("--web-port", type=port, default=8080, help="puerto web de SFTPGo")
    parser.add_argument("--sftp-port", type=port, default=2022, help="puerto SFTP")
    args = parser.parse_args()
    if len({args.port, args.web_port, args.sftp_port}) != 3:
        parser.error("Los tres puertos deben ser distintos.")
    env = os.environ.copy()
    env.update(ARCHIVOCLARO_WEB_PORT=str(args.web_port), ARCHIVOCLARO_SFTP_PORT=str(args.sftp_port))
    if hasattr(os, "getuid"):
        env["ARCHIVOCLARO_UID"] = str(os.getuid())
        env["ARCHIVOCLARO_GID"] = str(os.getgid())

    def compose(*cmd, capture=False):
        return subprocess.run(COMPOSE + list(cmd), cwd=ROOT, env=env, check=True,
                              text=True, capture_output=capture, timeout=300)

    try:
        if args.action == "ejemplos":
            if hasattr(os, "getuid") and os.getuid() == 0:
                raise RuntimeError("Usa un usuario normal.")
            examples()
            return 0
        preflight(env)
        if args.action == "diagnostico":
            print(f"Python {sys.version.split()[0]} | Docker local disponible")
            for label, number in (("ArchivoClaro", args.port), ("SFTPGo web", args.web_port), ("SFTP", args.sftp_port)):
                print(f"{label}: {number} {'libre' if available(number) else 'ocupado (puede ser el propio servicio)'}")
            compose("config", "--quiet")
            compose("ps")
            return 0
        if args.action == "detener":
            compose("down")
            print("Servidor detenido. Los archivos y la configuración se conservaron.")
            return 0
        if args.action == "estado":
            compose("ps")
            return 0
        if args.action == "registros":
            compose("logs", "--tail", "80", "sftpgo")
            return 0
        if args.action in ("iniciar", "panel") and not args.solo_servidor and not available(args.port):
            raise RuntimeError(f"El puerto {args.port} está ocupado. Cierra la instancia anterior o usa --port 8766.")
        if args.action == "iniciar":
            prepare()
            # Comprueba si otro clon está usando el nombre de proyecto fijo antes de recrear contenedores.
            compose("config", "--quiet")
            compose("up", "-d")
        running = compose("ps", "--status", "running", "--services", capture=True).stdout.split()
        if "sftpgo" not in running:
            raise RuntimeError("SFTPGo no está activo. Ejecuta primero la opción iniciar.")
        await_server(args.web_port, args.sftp_port)
        if args.action == "configurar":
            configure(args.web_port)
            return 0
        print(f"\nSFTPGo WebAdmin: http://127.0.0.1:{args.web_port}/web/admin", flush=True)
        print(f"SFTPGo WebClient: http://127.0.0.1:{args.web_port}/web/client", flush=True)
        print(f"SFTP: 127.0.0.1:{args.sftp_port}", flush=True)
        print("Primera vez: crea un administrador en WebAdmin; después ejecuta configurar en otra terminal para crear el usuario aula.", flush=True)
        print(f"Carpeta del usuario aula: {SHARED}", flush=True)
        if args.solo_servidor:
            return 0
        prepare()
        print(f"ArchivoClaro: http://127.0.0.1:{args.port}", flush=True)
        command = [sys.executable, str(ROOT / "app.py"), "--folder", str(SHARED), "--port", str(args.port),
                   "--sftp-web-port", str(args.web_port), "--sftp-port", str(args.sftp_port)]
        if args.no_browser:
            command.append("--no-browser")
        return subprocess.call(command, cwd=ROOT)
    except (OSError, RuntimeError, subprocess.CalledProcessError, subprocess.TimeoutExpired, URLError) as exc:
        print(f"\nNo se pudo completar la operación: {exc}", file=sys.stderr)
        print("Consulta docs/SERVIDOR_SFTPGO.md y ejecuta diagnostico. Si el puerto está ocupado, usa --web-port 8081 --sftp-port 2023.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

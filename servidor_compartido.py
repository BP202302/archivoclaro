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
import secrets
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, ProxyHandler
from archivoclaro.network import candidates, detect_ip, local_address, ensure_certificate, fingerprint, wait_lan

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
        version = subprocess.check_output(["docker", "info", "--format", "{{.ServerVersion}}"], text=True, env=env, timeout=30).strip()
        print(f"Docker Engine {version}", flush=True)
        return version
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


def prepare_aula(web_port, sftp_port, env):
    """Configuración explícita para una instalación de laboratorio nueva."""
    if os.name != "posix":
        raise RuntimeError("La preparación automática de aula requiere Linux.")
    credentials = ROOT / ".servidor" / "credenciales-aula.json"
    # No modificar instalaciones existentes ajenas al asistente.
    if not credentials.exists() and STATE.exists() and any(p.name != "lan-tls" for p in STATE.iterdir()):
        raise RuntimeError("Ya existe una instalación. Usa WebAdmin y configurar para conservar sus cuentas.")
    prepare()
    if not credentials.exists():
        values = {"admin": "Ac!" + secrets.token_urlsafe(18), "aula": "Au!" + secrets.token_urlsafe(18)}
        fd = os.open(credentials, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(values, handle)
    else:
        if credentials.is_symlink() or credentials.stat().st_mode & 0o077:
            raise RuntimeError("Protege credenciales-aula.json con permisos 600 antes de continuar.")
        values = json.loads(credentials.read_text(encoding="utf-8"))
    # El admin temporal se configura solo en localhost, antes de habilitar LAN.
    local_env = dict(env, AC_BOOTSTRAP_ADMIN=values["admin"])
    bootstrap = COMPOSE + ["-f", str(ROOT / "compose.bootstrap.yaml")]
    def run(command, *args, environment=env):
        return subprocess.run(command + list(args), cwd=ROOT, env=environment, check=True, timeout=300)
    run(bootstrap, "up", "-d", environment=local_env)
    try:
        await_server(web_port, sftp_port)
        base = f"http://127.0.0.1:{web_port}"
        auth = "Basic " + base64.b64encode(("admin:" + values["admin"]).encode()).decode()
        try:
            token = api(base, "/api/v2/token", authorization=auth)["access_token"]
        except HTTPError as exc:
            raise RuntimeError("El administrador existente no coincide. No se ha cambiado ninguna contraseña; usa WebAdmin.") from None
        bearer = "Bearer " + token
        try:
            existing = api(base, "/api/v2/users/aula", authorization=bearer)
        except HTTPError as exc:
            if exc.code != 404:
                raise
            existing = None
        if existing is None:
            user = {"username": "aula", "status": 1, "password": values["aula"],
                    "home_dir": "/srv/sftpgo/data/aula", "permissions": {"/": ["list", "upload", "download"]},
                    "filesystem": {"provider": 0}}
            api(base, "/api/v2/users", user, authorization=bearer)
        elif existing.get("home_dir") != "/srv/sftpgo/data/aula":
            raise RuntimeError("El usuario aula tiene otro directorio; revisa WebAdmin.")
        user_auth = "Basic " + base64.b64encode(("aula:" + values["aula"]).encode()).decode()
        try:
            api(base, "/api/v2/user/token", authorization=user_auth)["access_token"]
        except HTTPError:
            raise RuntimeError("La cuenta aula existente no coincide; no se ha cambiado su contraseña.") from None
    finally:
        # Retirar la contraseña de inicialización del entorno del contenedor.
        run(COMPOSE, "up", "-d", "--force-recreate")
        await_server(web_port, sftp_port)
    print("Cuentas del laboratorio preparadas: admin (administrador) y aula (cliente).", flush=True)
    print(f"Contraseñas guardadas SOLO en este equipo, permisos 600: {credentials}", flush=True)
    print("Para consultarlas: cat .servidor/credenciales-aula.json", flush=True)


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
    parser.add_argument("action", choices=["iniciar", "detener", "estado", "panel", "diagnostico", "configurar", "ejemplos", "registros", "red"], nargs="?", default="iniciar")
    parser.add_argument("--preparar-aula", action="store_true", help="crear admin y aula con contraseñas aleatorias en una instalación nueva de Linux")
    parser.add_argument("--no-browser", action="store_true", help="no abrir navegador; útil en Ubuntu Server")
    parser.add_argument("--solo-servidor", action="store_true", help="iniciar SFTPGo sin abrir ArchivoClaro")
    parser.add_argument("--port", type=port, default=8765, help="puerto de ArchivoClaro")
    parser.add_argument("--web-port", type=port, default=8080, help="puerto web de SFTPGo")
    parser.add_argument("--sftp-port", type=port, default=2022, help="puerto SFTP")
    parser.add_argument("--lan", action="store_true", help="habilitar cliente HTTPS y SFTP en la IPv4 privada de esta red autorizada")
    parser.add_argument("--lan-ip", help="elegir una IPv4 privada del equipo; implica --lan")
    parser.add_argument("--lan-port", type=port, default=8443, help="puerto HTTPS del cliente web LAN")
    args = parser.parse_args()
    if args.preparar_aula and args.action != "iniciar":
        parser.error("--preparar-aula solo se utiliza con iniciar.")
    lan = bool(args.lan or args.lan_ip) and args.action in ("iniciar", "panel", "diagnostico")
    if lan and args.lan_port in (args.port, args.web_port, args.sftp_port):
        parser.error("El puerto HTTPS LAN debe ser distinto de los otros tres.")
    if len({args.port, args.web_port, args.sftp_port}) != 3:
        parser.error("Los tres puertos deben ser distintos.")
    env = os.environ.copy()
    env.update(ARCHIVOCLARO_WEB_PORT=str(args.web_port), ARCHIVOCLARO_SFTP_PORT=str(args.sftp_port))
    if hasattr(os, "getuid"):
        env["ARCHIVOCLARO_UID"] = str(os.getuid())
        env["ARCHIVOCLARO_GID"] = str(os.getgid())

    command_base = list(COMPOSE)
    lan_ip = None
    cert = None

    def compose(*cmd, capture=False):
        return subprocess.run(command_base + list(cmd), cwd=ROOT, env=env, check=True,
                              text=True, capture_output=capture, timeout=300)

    try:
        if args.action == "red":
            try:
                print(f"IPv4 sugerida: {detect_ip()}")
            except RuntimeError as exc:
                print(exc)
            print("Otras interfaces: " + (", ".join(candidates()) or "ninguna detectada"))
            return 0
        if args.action == "ejemplos":
            if hasattr(os, "getuid") and os.getuid() == 0:
                raise RuntimeError("Usa un usuario normal.")
            examples()
            return 0
        version = preflight(env)
        if lan:
            try:
                major = int(version.split(".")[0])
            except ValueError:
                major = 0
            if major < 28:
                raise RuntimeError("Para exponer el modo LAN se requiere Docker Engine 28 o posterior por el aislamiento de puertos localhost. Usa modo local o actualiza Docker con autorización.")
            lan_ip = local_address(args.lan_ip) if args.lan_ip else detect_ip()
            env.update(ARCHIVOCLARO_LAN_IP=lan_ip, ARCHIVOCLARO_LAN_WEB_PORT=str(args.lan_port))
            command_base += ["-f", str(ROOT / "compose.lan.yaml")]
            print(f"IPv4 seleccionada: {lan_ip} (red privada autorizada).", flush=True)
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
            if args.preparar_aula:
                prepare_aula(args.web_port, args.sftp_port, env)
            prepare()
            # Valida el archivo Compose antes de crear o actualizar el contenedor.
            if lan:
                cert = ensure_certificate(STATE, lan_ip)
            compose("config", "--quiet")
            compose("up", "-d", *(["--force-recreate"] if lan else []))
        running = compose("ps", "--status", "running", "--services", capture=True).stdout.split()
        if "sftpgo" not in running:
            raise RuntimeError("SFTPGo no está activo. Ejecuta primero la opción iniciar.")
        await_server(args.web_port, args.sftp_port)
        if lan:
            if cert is None:
                cert = STATE / "lan-tls" / lan_ip / "cert.pem"
                if not cert.is_file():
                    raise RuntimeError("No existe el certificado para esta IP. Reinicia con iniciar --lan.")
            wait_lan(lan_ip, args.lan_port, args.sftp_port, cert)
            print(f"\nCLIENTE EN OTRA PC: https://{lan_ip}:{args.lan_port}/web/client", flush=True)
            print(f"SFTP EN OTRA PC: sftp -P {args.sftp_port} aula@{lan_ip}", flush=True)
            print(f"Certificado público: {cert}", flush=True)
            print(f"Huella SHA-256: {fingerprint(cert)}", flush=True)
            print("Verifica el certificado desde un canal de confianza antes de introducir credenciales. No compartas key.pem.", flush=True)
        if args.action == "configurar":
            configure(args.web_port)
            return 0
        print(f"\nSFTPGo WebAdmin: http://127.0.0.1:{args.web_port}/web/admin", flush=True)
        print(f"SFTPGo WebClient: http://127.0.0.1:{args.web_port}/web/client", flush=True)
        print(f"SFTP: 127.0.0.1:{args.sftp_port}", flush=True)
        if not args.preparar_aula:
            print("Primera vez: crea un administrador en WebAdmin; después ejecuta configurar en otra terminal para crear el usuario aula.", flush=True)
        print(f"Carpeta del usuario aula: {SHARED}", flush=True)
        if args.solo_servidor:
            return 0
        prepare()
        print(f"ArchivoClaro: http://127.0.0.1:{args.port}", flush=True)
        command = [sys.executable, str(ROOT / "app.py"), "--folder", str(SHARED), "--port", str(args.port),
                   "--sftp-web-port", str(args.web_port), "--sftp-port", str(args.sftp_port)]
        if lan:
            command.extend(["--lan-ip", lan_ip, "--lan-port", str(args.lan_port)])
        if args.no_browser:
            command.append("--no-browser")
        return subprocess.call(command, cwd=ROOT)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError, subprocess.TimeoutExpired, URLError) as exc:
        print(f"\nNo se pudo completar la operación: {exc}", file=sys.stderr)
        print("Consulta docs/SERVIDOR_SFTPGO.md y ejecuta diagnostico. Si el puerto está ocupado, usa --web-port 8081 --sftp-port 2023.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

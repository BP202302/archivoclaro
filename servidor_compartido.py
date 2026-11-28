#!/usr/bin/env python3
"""Inicia un laboratorio local de SFTPGo y ArchivoClaro, sin exponer documentos personales."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
DATA = ROOT / ".servidor" / "data"
STATE = ROOT / ".servidor" / "state"
SHARED = DATA / "data" / "aula"
COMPOSE = ["docker", "compose", "-p", "archivoclaro-sftpgo", "-f", str(ROOT / "compose.yaml")]


def prepare():
    for path in (SHARED, DATA / "backups", STATE):
        path.mkdir(parents=True, exist_ok=True)
    # No se crean contraseñas ni se copian documentos personales.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["iniciar", "detener", "estado", "panel"], nargs="?", default="iniciar")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    env = os.environ.copy()
    if hasattr(os, "getuid"):
        if os.getuid() == 0:
            parser.error("Ejecuta este programa como usuario normal, no como root. Configura antes el acceso a Docker.")
        env["ARCHIVOCLARO_UID"] = str(os.getuid())
        env["ARCHIVOCLARO_GID"] = str(os.getgid())
    def compose(*cmd):
        subprocess.run(COMPOSE + list(cmd), cwd=ROOT, env=env, check=True)
    try:
        if args.action == "detener":
            compose("down")
            return 0
        if args.action == "estado":
            compose("ps")
            return 0
        prepare()
        if args.action == "iniciar":
            compose("up", "-d")
            print("\nSFTPGo WebAdmin: http://127.0.0.1:8080/web/admin", flush=True)
            print("SFTPGo WebClient: http://127.0.0.1:8080/web/client", flush=True)
            print("SFTP: 127.0.0.1:2022", flush=True)
            print("Primera vez: crea el administrador y un usuario aula; directorio /srv/sftpgo/data/aula.", flush=True)
            print("Espera a que el servicio termine de arrancar y abre WebAdmin. No uses credenciales personales.", flush=True)
        print(f"Carpeta compartida en este equipo: {SHARED}", flush=True)
        print("ArchivoClaro: http://127.0.0.1:8765", flush=True)
        command = [sys.executable, str(ROOT / "app.py"), "--folder", str(SHARED)]
        if args.no_browser:
            command.append("--no-browser")
        return subprocess.call(command, cwd=ROOT)
    except FileNotFoundError:
        print("No se encuentra Docker. Instala Docker Engine con Compose v2 o Docker Desktop.", file=sys.stderr)
        return 1
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"No se pudo completar la operación: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

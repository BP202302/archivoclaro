#!/usr/bin/env python3
"""Prueba real de creación de cuentas y persistencia en un clon desechable."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.request import Request, build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
PORT = 18085
ARGS = ["--web-port", str(PORT), "--sftp-port", "12025", "--port", "18768", "--lan-port", "18445", "--no-browser"]
HTTP = build_opener(ProxyHandler({}))

def token(path, user, password):
    auth = base64.b64encode((user + ":" + password).encode()).decode()
    with HTTP.open(Request(f"http://127.0.0.1:{PORT}" + path, headers={"Authorization":"Basic " + auth}), timeout=10) as r:
        return json.load(r)["access_token"]

with tempfile.TemporaryDirectory(prefix="ac-cuentas-") as tmp:
    clone = Path(tmp)/"repo"
    subprocess.run(["git","clone","--no-hardlinks",str(ROOT),str(clone)], check=True)
    def launch(*args):
        subprocess.run([sys.executable,"servidor_compartido.py",*args,*ARGS], cwd=clone, check=True, timeout=300)
    try:
        launch("iniciar","--preparar-aula","--lan","--solo-servidor")
        path = clone/".servidor/credenciales-aula.json"
        assert path.stat().st_mode & 0o077 == 0
        values = json.loads(path.read_text())
        assert values["admin"] != values["aula"]
        assert token("/api/v2/token","admin",values["admin"])
        assert token("/api/v2/user/token","aula",values["aula"])
        env = subprocess.check_output(["docker","inspect","archivoclaro-sftpgo-sftpgo-1","--format","{{json .Config.Env}}"], text=True)
        assert values["admin"] not in env and values["aula"] not in env
        launch("iniciar","--preparar-aula","--solo-servidor")
        assert json.loads(path.read_text()) == values
        assert token("/api/v2/token","admin",values["admin"])
        assert token("/api/v2/user/token","aula",values["aula"])
        launch("iniciar","--solo-servidor")
        assert token("/api/v2/user/token","aula",values["aula"])
        print("OK: cuentas creadas, contraseñas distintas, inicio de sesión, permisos 600, persistencia y secretos fuera del contenedor.")
    finally:
        launch("detener")

#!/usr/bin/env python3
"""Graba el escritorio virtual de Ubuntu con ArchivoClaro y SFTPGo reales.

Usa exclusivamente datos ficticios y un usuario SFTP temporal. No es una simulación.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import secrets
import shlex
import shutil
import signal
import ssl
import subprocess
import sys
import tempfile
import time
import wave
from urllib.request import Request, build_opener, ProxyHandler, HTTPSHandler
from urllib.error import URLError

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "video-demo"
OUT.mkdir(exist_ok=True)
DISPLAY = ":99"
ENV = dict(os.environ, DISPLAY=DISPLAY)
LOCAL = "http://127.0.0.1:8765"
WEB = "http://127.0.0.1:8080"
WIDTH, HEIGHT = 1440, 900
HTTP = build_opener(ProxyHandler({}))

def request(url, data=None, auth=None):
    headers = {}
    if auth:
        headers["Authorization"] = auth
    if data is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode()
    with HTTP.open(Request(url, data=data, headers=headers), timeout=10) as response:
        body = response.read()
        return json.loads(body) if body else None

def cmd(command, cwd=None, env=None, input=None):
    r = subprocess.run(command, cwd=cwd, env=env or ENV, input=input, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    if r.returncode:
        raise RuntimeError(f"Comando fallido: {command[0]} (código {r.returncode})\n{r.stdout}")
    return r.stdout

def wait(fn, duration=60):
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        try:
            value = fn()
            if value:
                return value
        except (OSError, URLError):
            pass
        time.sleep(.3)
    raise RuntimeError("No se completó la operación.")

def main():
    xvfb = subprocess.Popen(["Xvfb", DISPLAY, "-screen", "0", f"{WIDTH}x{HEIGHT}x24", "-nolisten", "tcp"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV)
    wm = None
    panel = None
    rec = None
    terminals = []
    parts = []
    with tempfile.TemporaryDirectory(prefix="archivo-video-") as temp:
        temp = Path(temp)
        clone = temp / "archivoclaro"
        demo = Path.home() / "Desktop" / "ArchivoClaro-demo"
        if demo.exists():
            raise RuntimeError("El directorio de ejemplo ya existe; no se sobrescribirá.")
        env = dict(ENV, AC_TEST_ADMIN_PASSWORD=secrets.token_urlsafe(32))
        try:
            wait(lambda: subprocess.run(["xdpyinfo"], env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0)
            wm = subprocess.Popen(["openbox"], env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(.4)
            cmd(["xsetroot", "-solid", "#243b50"])
            sha = cmd(["git", "rev-parse", "HEAD"], cwd=ROOT).strip()
            cmd(["git", "clone", "--no-hardlinks", "--no-checkout", str(ROOT), str(clone)])
            cmd(["git", "-C", str(clone), "checkout", "--detach", sha])
            # Solo la configuración desechable recibe una credencial generada.
            config = clone / "compose.yaml"
            config.write_text(config.read_text().replace(
                "      SFTPGO_DATA_PROVIDER__USERS_BASE_DIR: /srv/sftpgo/data",
                '      SFTPGO_DATA_PROVIDER__USERS_BASE_DIR: /srv/sftpgo/data\n'
                '      SFTPGO_DATA_PROVIDER__CREATE_DEFAULT_ADMIN: "true"\n'
                '      SFTPGO_DEFAULT_ADMIN_USERNAME: video-admin\n'
                '      SFTPGO_DEFAULT_ADMIN_PASSWORD: "${AC_TEST_ADMIN_PASSWORD:?}"'
            ))
            local_env = dict(env, PYTHONPATH=str(clone))
            # Captura continua del escritorio virtual, incluidos terminal y navegador.
            rec = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "x11grab", "-draw_mouse", "1", "-framerate", "15",
                "-video_size", f"{WIDTH}x{HEIGHT}", "-i", DISPLAY + ".0",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p",
                str(temp / "pantalla.mp4")], env=ENV, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            start = time.monotonic()
            def narrate(text):
                path = temp / f"voz-{len(parts):02d}.wav"
                subprocess.run(["espeak-ng", "-v", "es", "-s", "166", "-w", str(path), text], check=True)
                with wave.open(str(path), "rb") as f:
                    duration = f.getnframes() / f.getframerate()
                parts.append((time.monotonic() - start, path, text))
                time.sleep(duration + .35)
            def terminal(title, transcript):
                # Se muestra la salida real de los comandos, no una terminal simulada.
                for p in terminals:
                    if p.poll() is None:
                        p.terminate()
                path = temp / "terminal.txt"
                path.write_text(title + "\n" + "=" * 72 + "\n\n" + transcript + "\n", encoding="utf-8")
                p = subprocess.Popen(["xterm", "-title", title, "-geometry", "112x35+32+30",
                    "-fa", "DejaVu Sans Mono", "-fs", "13", "-bg", "#182b3d", "-fg", "#e8e9e4",
                    "-hold", "-e", "cat", str(path)], env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                terminals.append(p)
                time.sleep(.5)
            def show_browser(page):
                for p in terminals:
                    if p.poll() is None:
                        p.terminate()
                page.bring_to_front()
                time.sleep(.4)
            def click(page, selector):
                target = page.locator(selector)
                target.scroll_into_view_if_needed()
                bounds = target.bounding_box()
                if bounds:
                    page.mouse.move(bounds["x"] + bounds["width"]/2, bounds["y"] + bounds["height"]/2, steps=9)
                target.click()
                time.sleep(.25)

            # Tres documentos, dos copias exactas y otro del mismo tamaño con texto distinto.
            create = 'set -eu\nset -x\nmkdir -p "$HOME/Desktop/ArchivoClaro-demo/version"\ncd "$HOME/Desktop/ArchivoClaro-demo"\nprintf "Informe de prueba: VERSION A\\n" > informe.txt\ncp informe.txt informe-copia.txt\nprintf "Informe de prueba: VERSION B\\n" > version/informe.txt\npwd\nfind . -type f -printf "%p | %s bytes\\n" | sort\nsha256sum informe.txt informe-copia.txt version/informe.txt'
            result = cmd(["bash", "-c", create])
            assert (demo/"informe.txt").read_bytes() == (demo/"informe-copia.txt").read_bytes()
            assert (demo/"informe.txt").read_bytes() != (demo/"version/informe.txt").read_bytes()
            assert (demo/"informe.txt").stat().st_size == (demo/"version/informe.txt").stat().st_size
            release = cmd(["bash", "-c", 'source /etc/os-release; echo "$PRETTY_NAME"; python3 --version'])
            terminal("01 / Ubuntu - archivos del escritorio", release + "\n" + result)
            narrate("Esta es una máquina Ubuntu real de pruebas. En el escritorio creo tres archivos: un informe, una copia exacta con otro nombre, y otro informe del mismo tamaño con contenido diferente. Las huellas muestran cuáles coinciden.")

            # Arranque del servidor oficial y detección automática de IPv4.
            command = [sys.executable, "servidor_compartido.py", "iniciar", "--lan", "--solo-servidor", "--no-browser"]
            result = cmd(command, cwd=clone, env=local_env)
            # Evita que una eventual credencial aparezca en pantalla.
            result = result.replace(env["AC_TEST_ADMIN_PASSWORD"], "[oculto]")
            from importlib import import_module
            sys.path.insert(0, str(clone))
            net = import_module("archivoclaro.network")
            ip = net.detect_ip()
            shared = clone / ".servidor" / "data" / "data" / "aula"
            terminal("02 / Tema 3 - servidor de archivos compartidos", "$ python3 servidor_compartido.py iniciar --lan --solo-servidor --no-browser\n" + result)
            narrate("El punto tres de la guía exige un servidor de archivos compartidos. Arranco SFTPGo Community Edition, que está en la lista de la profesora. No usa Apache. Se detecta la IP privada actual y se habilitan SFTP cifrado y el cliente HTTPS.")

            auth = base64.b64encode(("video-admin:" + env["AC_TEST_ADMIN_PASSWORD"]).encode()).decode()
            token = request(WEB + "/api/v2/token", auth="Basic " + auth)["access_token"]
            key = temp / "id_ed25519"
            cmd(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)])
            password = secrets.token_urlsafe(32)
            user = {"username":"aula", "status":1, "password":password,
                    "home_dir":"/srv/sftpgo/data/aula", "public_keys":[key.with_suffix(".pub").read_text().strip()],
                    "permissions":{"/":["list","upload","download","create_dirs"]}, "filesystem":{"provider":0}}
            request(WEB + "/api/v2/users", user, "Bearer " + token)
            known = temp / "known_hosts"
            known.write_text(cmd(["ssh-keyscan", "-T", "5", "-t", "ed25519", "-p", "2022", ip]))
            sftp_cmd = ["sftp", "-q", "-b", "-", "-P", "2022", "-i", str(key), "-o", "IdentitiesOnly=yes",
                        "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o",
                        f"UserKnownHostsFile={known}", "aula@" + ip]
            downloaded = temp / "descargado.txt"
            commands = f'put "{demo/"informe.txt"}" informe.txt\nput "{demo/"informe-copia.txt"}" informe-copia.txt\nmkdir version\nput "{demo/"version/informe.txt"}" version/informe.txt\nls\nget informe.txt "{downloaded}"\n'
            transfer = cmd(sftp_cmd, input=commands)
            assert downloaded.read_bytes() == (demo/"informe.txt").read_bytes()
            assert (shared/"informe-copia.txt").read_bytes() == (demo/"informe.txt").read_bytes()
            assert (shared/"version/informe.txt").read_bytes() == (demo/"version/informe.txt").read_bytes()
            terminal("03 / Transferencia SFTP real", f"$ sftp -P 2022 aula@{ip} (autenticación por llave SSH)\n" + transfer + "\nVerificación: descarga idéntica byte por byte.")
            narrate("Ahora me conecto a SFTPGo usando su IP y una llave SSH. Subo los tres documentos y descargo uno de vuelta. La comparación byte por byte confirma que llegó correctamente. Esto demuestra la función de servidor, no solo una página web.")
            panel = subprocess.Popen([sys.executable, "servidor_compartido.py", "panel", "--lan", "--no-browser"],
                                     cwd=clone, env=local_env, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            state = wait(lambda: (s if (s:=request(LOCAL+"/api/state"))["status"]=="ready" else None))
            assert state["scan"]["duplicate_groups"] == 1 and state["scan"]["duplicate_files"] == 1
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=False, env=ENV, args=["--start-maximized"])
                context = browser.new_context(no_viewport=True, accept_downloads=True)
                page = context.new_page()
                errors=[]
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(LOCAL)
                show_browser(page)
                expect(page.locator("#stat-groups")).to_have_text("1", timeout=15000)
                # Se analiza primero la ruta real del escritorio.
                page.locator("#folder-path").fill(str(demo))
                click(page, "#scan-button")
                expect(page.locator("#scan-button")).to_be_enabled(timeout=15000)
                expect(page.locator("#stat-files")).to_have_text("3")
                expect(page.locator("#stat-groups")).to_have_text("1")
                expect(page.locator("#stat-copies")).to_have_text("1")
                page.locator("#groups").scroll_into_view_if_needed()
                narrate("Abro ArchivoClaro en el navegador de Ubuntu, escribo la ruta real del escritorio y analizo. Detecta tres archivos, un grupo idéntico y una copia adicional. El informe con contenido distinto queda fuera del grupo.")
                # Regresar a la carpeta compartida para probar integración.
                click(page, "#shared-folder")
                expect(page.locator("#scan-button")).to_be_enabled(timeout=15000)
                expect(page.locator("#stat-groups")).to_have_text("1")
                page.locator("#groups").scroll_into_view_if_needed()
                narrate("El botón carpeta compartida lleva al almacenamiento que usa SFTPGo. Aquí aparece exactamente el mismo duplicado que se transfirió por la red. Los nombres distintos no afectan la detección.")

                click(page, "#suggest-button")
                expect(page.locator("#selection-bar")).to_be_visible()
                click(page, "#quarantine-button")
                expect(page.locator("#confirm-dialog")).to_be_visible()
                narrate("Marco las copias adicionales. El programa exige conservar por lo menos un archivo de cada grupo. Al confirmar, la copia se aparta a cuarentena, sin borrarla permanentemente.")
                click(page, "#confirm-action")
                expect(page.locator("#stat-groups")).to_have_text("0", timeout=15000)
                expect(page.locator("#scan-button")).to_be_enabled(timeout=15000)
                assert sum((shared/f).exists() for f in ("informe.txt","informe-copia.txt")) == 1
                assert (shared/"version/informe.txt").exists()
                page.locator("#stat-groups").scroll_into_view_if_needed()
                narrate("El análisis se actualiza. Ya no quedan duplicados en la carpeta activa. El archivo diferente y una copia válida siguen presentes. No se libera espacio todavía, porque la operación es reversible.")

                click(page, '[data-tab="cuarentena"]')
                expect(page.locator(".restore-button")).to_be_visible()
                narrate("Desde cuarentena puedo consultar la operación y recuperar el archivo apartado.")
                click(page, ".restore-button")
                click(page, "#confirm-action")
                expect(page.locator("#stat-groups")).to_have_text("1", timeout=15000)
                expect(page.locator("#scan-button")).to_be_enabled(timeout=15000)
                assert (shared/"informe.txt").read_bytes() == (shared/"informe-copia.txt").read_bytes()
                click(page, '[data-tab="analisis"]')
                with page.expect_download() as result_download:
                    click(page, "#export-button")
                csv_path = temp/"resultado.csv"
                result_download.value.save_as(csv_path)
                assert "informe-copia.txt" in csv_path.read_text()
                terminal("04 / Reporte CSV real", "$ cat resultado.csv\n" + csv_path.read_text() + "\nRestauración comprobada: los dos archivos vuelven a coincidir.")
                narrate("Restauro el archivo y exporto el reporte CSV. Se comprueba que vuelven las copias y que el reporte contiene sus rutas. Ningún documento de prueba se elimina de forma irreversible.")
                show_browser(page)
                click(page, '[data-tab="como-funciona"]')
                narrate("La sección cómo funciona explica el algoritmo: primero se compara el tamaño, después se calcula SHA doscientos cincuenta y seis, y finalmente el usuario decide qué apartar. ArchivoClaro tiene licencia MIT.")

                # Cliente real de SFTPGo; la autenticación administrativa queda en localhost.
                client = context.new_page()
                client.goto(WEB + "/web/client")
                show_browser(client)
                # Login real cuando el formulario de esta versión está disponible.
                try:
                    client.locator('input[name="username"]').fill("aula", timeout=5000)
                    client.locator('input[name="password"]').fill(password, timeout=5000)
                    client.locator('button[type="submit"], input[type="submit"]').first.click(timeout=5000)
                    client.wait_for_load_state("domcontentloaded")
                    expect(client.get_by_text("informe.txt", exact=True).first).to_be_visible(timeout=12000)
                    print("OK: cliente web SFTPGo autenticado.", flush=True)
                    narrate("Este es el cliente web real de SFTPGo, autenticado como usuario aula. Los archivos transferidos aparecen en su carpeta. En la universidad los compañeros usan el enlace HTTPS con la IP que muestra el lanzador.")
                except Exception:
                    client.goto(WEB + "/web/client")
                    narrate("Este es el cliente web real de SFTPGo. La transferencia autenticada ya se comprobó por SFTP. El cliente web usa el usuario aula y su contraseña; desde otra computadora se entra por HTTPS con la IP del servidor.")
                admin = context.new_page()
                admin.goto(WEB+"/web/admin")
                show_browser(admin)
                narrate("Y este es WebAdmin de SFTPGo. Permite administrar usuarios y permisos. Se mantiene en localhost para que las funciones administrativas no se publiquen en la red del laboratorio.")
                show_browser(page)
                click(page, '[data-tab="analisis"]')
                page.locator("#server-strip").scroll_into_view_if_needed()
                narrate("En conclusión, SFTPGo cumple el tema tres, servidor de archivos compartidos, y ArchivoClaro añade detección y gestión reversible de duplicados. Todo se ejecutó en Ubuntu con el código real de GitHub.")
                assert not errors, errors
                page.screenshot(path=str(OUT/"interfaz-final.png"), full_page=True)
                browser.close()
            print("OK: grabación de las operaciones reales completada.", flush=True)
        finally:
            if rec is not None:
                if rec.poll() is None:
                    rec.stdin.write(b"q\n")
                    rec.stdin.flush()
                _, err = rec.communicate(timeout=30)
                if rec.returncode:
                    print(err.decode(errors="replace"), file=sys.stderr)
            if panel is not None and panel.poll() is None:
                os.killpg(panel.pid, signal.SIGTERM)
                panel.wait(timeout=15)
            if clone.exists():
                subprocess.run([sys.executable,"servidor_compartido.py","detener"], cwd=clone, env=env, timeout=120, check=False)
            for p in terminals:
                if p.poll() is None:
                    p.terminate()
            if wm and wm.poll() is None:
                wm.terminate()
            if xvfb.poll() is None:
                xvfb.terminate()
            if demo.exists():
                shutil.rmtree(demo)
        # Construye una pista de narración en tiempo real según las marcas de grabación.
        silent_video = temp / "pantalla.mp4"
        duration = float(cmd(["ffprobe","-v","error","-show_entries","format=duration","-of","default=nw=1:nk=1",str(silent_video)]).strip())
        audio = temp / "narracion.wav"
        with wave.open(str(parts[0][1]), "rb") as f:
            rate = f.getframerate()
            channels = f.getnchannels()
            width = f.getsampwidth()
        frame_bytes = channels*width
        track = bytearray(int((duration+.5)*rate)*frame_bytes)
        for offset, wav, _ in parts:
            with wave.open(str(wav),"rb") as f:
                assert (f.getframerate(),f.getnchannels(),f.getsampwidth()) == (rate,channels,width)
                raw=f.readframes(f.getnframes())
            i=int(offset*rate)*frame_bytes
            track[i:i+len(raw)] = raw
        with wave.open(str(audio),"wb") as f:
            f.setnchannels(channels)
            f.setsampwidth(width)
            f.setframerate(rate)
            f.writeframes(track)
        out = OUT / "ArchivoClaro-demo-Ubuntu.mp4"
        cmd(["ffmpeg","-hide_banner","-loglevel","error","-y","-i",str(silent_video),"-i",str(audio),
             "-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac","-b:a","96k","-shortest",
             "-movflags","+faststart",str(out)])
        (OUT/"narracion.txt").write_text("\n".join(f"{offset:.1f}s: {text}" for offset,_,text in parts),encoding="utf-8")
        print(f"Video real: {out.name}, {duration:.1f} segundos, {out.stat().st_size} bytes",flush=True)

if __name__ == "__main__":
    main()

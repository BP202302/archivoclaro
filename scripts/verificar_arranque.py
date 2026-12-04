#!/usr/bin/env python3
"""Comprueba una instalación nueva desde Git, con SFTPGo real y navegador Chromium."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from urllib.error import URLError

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
PANEL = "http://127.0.0.1:18765"
WEB = "http://127.0.0.1:18080"


def wait_panel(process):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("El lanzador del panel terminó antes de abrir.")
        try:
            with urlopen(PANEL + "/api/state", timeout=2) as response:
                data = json.load(response)
            if data["status"] == "ready":
                return data
            if data["status"] == "error":
                raise RuntimeError(data["error"])
        except (OSError, URLError):
            pass
        time.sleep(0.3)
    raise RuntimeError("ArchivoClaro no respondió.")


def verify():
    artifacts = ROOT / "capturas-prueba"
    artifacts.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ac-clon-limpio-") as tmp:
        clone = Path(tmp) / "archivoclaro"
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        subprocess.run(["git", "clone", "--no-hardlinks", "--no-checkout", str(ROOT), str(clone)], check=True)
        subprocess.run(["git", "-C", str(clone), "checkout", "--detach", sha], check=True)
        args = ["--port", "18765", "--web-port", "18080", "--sftp-port", "12022", "--no-browser"]
        def launch(action, *extra):
            subprocess.run([sys.executable, "servidor_compartido.py", action, *args, *extra],
                           cwd=clone, check=True, timeout=360)

        process = None
        try:
            launch("diagnostico")
            launch("iniciar", "--solo-servidor")
            launch("ejemplos")
            launch("ejemplos")  # La segunda ejecución no sobrescribe.
            launch("estado")
            process = subprocess.Popen([sys.executable, "servidor_compartido.py", "panel", *args], cwd=clone, start_new_session=True)
            state = wait_panel(process)
            assert state["server_info"]["web_port"] == 18080
            assert state["server_info"]["sftp_port"] == 12022
            assert state["scan"]["duplicate_groups"] == 1
            assert state["scan"]["duplicate_files"] == 1
            print("OK: clon limpio, diagnóstico, arranque real, puertos personalizados y carpeta compartida.", flush=True)
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                context = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(PANEL)
                page.locator(".group-card").wait_for()
                assert page.locator("#server-strip").is_visible()
                assert page.locator("#server-client").get_attribute("href") == WEB + "/web/client"
                assert page.locator("#server-admin").get_attribute("href") == WEB + "/web/admin"
                assert page.locator("#duplicate-meter").is_visible()
                page.screenshot(path=str(artifacts / "01-escritorio.png"), full_page=True)
                page.locator("#shared-folder").click()
                expect(page.locator("#scan-button")).to_be_enabled(timeout=15000)
                page.locator("#suggest-button").click()
                assert page.locator("#selection-bar").is_visible()
                page.locator("#quarantine-button").click()
                page.locator("#confirm-action").click()
                expect(page.locator("#stat-groups")).to_have_text("0", timeout=15000)
                expect(page.locator("#scan-button")).to_be_enabled(timeout=15000)
                page.locator('[data-tab="cuarentena"]').click()
                page.locator(".restore-button").click()
                page.locator("#confirm-action").click()
                expect(page.locator("#stat-groups")).to_have_text("1", timeout=15000)
                expect(page.locator("#scan-button")).to_be_enabled(timeout=15000)
                page.locator('[data-tab="analisis"]').click()
                with page.expect_download() as download:
                    page.locator("#export-button").click()
                assert download.value.suggested_filename == "archivoclaro-duplicados.csv"
                assert not errors, errors
                for width, height in ((1440, 900), (1024, 768), (390, 844)):
                    page.set_viewport_size({"width": width, "height": height})
                    page.wait_for_timeout(100)
                    overflow = page.evaluate("() => document.documentElement.scrollWidth > innerWidth + 1")
                    assert not overflow, f"Desbordamiento horizontal a {width}px"
                    if width == 390:
                        page.screenshot(path=str(artifacts / "02-movil.png"), full_page=True)
                browser.close()
            print("OK: navegación, accesos a SFTPGo, selección, cuarentena, restauración, CSV y diseño adaptable.", flush=True)
        finally:
            if process:
                import os
                import signal
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                process.wait(timeout=15)
            launch("detener")
    print("Verificación de arranque y navegador completada.", flush=True)


if __name__ == "__main__":
    verify()

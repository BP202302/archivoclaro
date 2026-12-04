"""Interfaz HTTP local. El trabajo de archivos está separado en core.py."""

from __future__ import annotations

import csv
import io
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from .core import list_quarantines, quarantine_files, restore_quarantine, scan_directory

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
MAX_BODY_BYTES = 1024 * 1024


class AppState:
    """Un trabajo a la vez; el panel puede consultar su estado sin bloquearse."""

    def __init__(self, demo_path: Path | None = None):
        self.lock = threading.RLock()
        self.token = secrets.token_urlsafe(32)
        self.status = "idle"
        self.error: str | None = None
        self.scan: dict | None = None
        self.history: list = []
        self.last_action: dict | None = None
        self.demo_path = str(demo_path) if demo_path else None
        self.server_info: dict | None = None
        self.recursive = True
        self.worker: threading.Thread | None = None

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "token": self.token,
                "status": self.status,
                "error": self.error,
                "demo_path": self.demo_path,
                "server_info": self.server_info,
                "scan": self.scan,
                "history": self.history,
                "last_action": self.last_action,
            }

    def start(self, status: str, work: Callable[[], None]) -> None:
        with self.lock:
            if self.status in {"scanning", "working"}:
                raise ValueError("Hay una operación en curso. Espera a que termine.")
            self.status, self.error = status, None

            def run():
                try:
                    work()
                except (OSError, ValueError) as exc:
                    with self.lock:
                        self.status, self.error = "error", str(exc)
                        # Una operación interrumpida puede haber dejado un diario
                        # recuperable. Permite verlo sin ocultar el error original.
                        if self.scan:
                            try:
                                self.history = list_quarantines(self.scan["root"])
                            except (OSError, ValueError):
                                pass
                except Exception:
                    with self.lock:
                        self.status = "error"
                        self.error = "Error inesperado. Conserva tus archivos y vuelve a analizar la carpeta."
                else:
                    with self.lock:
                        self.status = "ready"

            # Una operación de archivos ya iniciada termina antes de salir.
            self.worker = threading.Thread(target=run, name="archivoclaro-job", daemon=False)
            self.worker.start()

    def scan_folder(self, path: str, recursive: bool = True) -> None:
        def work():
            result = scan_directory(path, recursive=recursive)
            history = list_quarantines(result["root"])
            with self.lock:
                self.scan, self.history = result, history
                self.recursive, self.last_action = recursive, None

        self.start("scanning", work)

    def quarantine(self, scan_id: str, file_ids: list[str]) -> None:
        with self.lock:
            if not self.scan or self.scan["id"] != scan_id:
                raise ValueError("El análisis cambió. Vuelve a seleccionar las copias.")
            scan, recursive = self.scan, self.recursive

            def work():
                action = quarantine_files(scan, file_ids)
                # Guarda el resultado antes de actualizar la vista, incluso si
                # posteriormente no se puede volver a leer alguna carpeta.
                with self.lock:
                    self.last_action = {**action, "action": "quarantine"}
                result = scan_directory(scan["root"], recursive=recursive)
                history = list_quarantines(scan["root"])
                with self.lock:
                    self.scan, self.history = result, history

            self.start("working", work)

    def restore(self, root: str, operation_id: str) -> None:
        with self.lock:
            if not self.scan or root != self.scan["root"]:
                raise ValueError("Primero analiza la carpeta que contiene esta cuarentena.")
            recursive = self.recursive

            def work():
                action = restore_quarantine(root, operation_id)
                with self.lock:
                    self.last_action = {**action, "action": "restore"}
                result = scan_directory(root, recursive=recursive)
                history = list_quarantines(root)
                with self.lock:
                    self.scan, self.history = result, history

            self.start("working", work)


def safe_csv_cell(value: object) -> str:
    """Evita interpretar un nombre de archivo como fórmula en una hoja de cálculo."""
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


def export_csv(scan: dict) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["grupo", "tamano_bytes", "sha256", "ruta_relativa", "sugerencia"])
    for number, group in enumerate(scan["groups"], start=1):
        for index, file in enumerate(group["files"]):
            writer.writerow([
                number, group["size"], group["sha256"],
                safe_csv_cell(file["relative_path"]),
                "Conservar" if index == 0 else "Copia candidata; revisar antes de apartar",
            ])
    return output.getvalue().encode("utf-8-sig")


def make_server(state: AppState, port: int = 8765) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        server_version = "ArchivoClaro/1.1"
        sys_version = ""

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def log_message(self, format, *args):
            # No imprime nombres de archivos ni rutas personales en la consola.
            pass

        def send_content(self, status: int, content: bytes, content_type: str,
                         extra_headers: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            for key, value in (extra_headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if self.command != "HEAD":
                try:
                    self.wfile.write(content)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def send_json(self, status: int, payload: dict):
            self.send_content(status, json.dumps(payload, ensure_ascii=True).encode("utf-8"),
                              "application/json; charset=utf-8")

        def is_local_request(self) -> bool:
            bound_port = self.server.server_address[1]
            hosts = {f"127.0.0.1:{bound_port}", f"localhost:{bound_port}"}
            if bound_port == 80:
                hosts.update({"127.0.0.1", "localhost"})
            if self.headers.get("Host", "").lower() not in hosts:
                self.send_json(403, {"error": "Este panel solo admite acceso local."})
                return False
            origin = self.headers.get("Origin")
            if origin is not None and origin not in {f"http://{host}" for host in hosts}:
                self.send_json(403, {"error": "Origen no permitido."})
                return False
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                self.send_json(403, {"error": "Solicitud externa no permitida."})
                return False
            return True

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if not self.is_local_request():
                return
            path = urlsplit(self.path).path
            if path == "/api/state":
                self.send_json(200, state.snapshot())
            elif path == "/api/export.csv":
                snapshot = state.snapshot()
                if snapshot["scan"] is None:
                    self.send_json(409, {"error": "Analiza una carpeta antes de exportar."})
                    return
                self.send_content(200, export_csv(snapshot["scan"]), "text/csv; charset=utf-8",
                                  {"Content-Disposition": 'attachment; filename="archivoclaro-duplicados.csv"'})
            else:
                assets = {"/": ("index.html", "text/html"),
                          "/index.html": ("index.html", "text/html"),
                          "/styles.css": ("styles.css", "text/css"),
                          "/app.js": ("app.js", "text/javascript"),
                          "/favicon.svg": ("favicon.svg", "image/svg+xml")}
                if path not in assets:
                    self.send_json(404, {"error": "Página no encontrada."})
                    return
                filename, content_type = assets[path]
                try:
                    content = (STATIC_DIR / filename).read_bytes()
                except OSError:
                    self.send_json(404, {"error": "Recurso no encontrado."})
                    return
                self.send_content(200, content, content_type + "; charset=utf-8")

        def do_POST(self):
            if not self.is_local_request():
                return
            supplied_token = self.headers.get("X-ArchivoClaro-Token", "")
            if not supplied_token.isascii() or not secrets.compare_digest(supplied_token, state.token):
                self.send_json(403, {"error": "Sesión no válida. Recarga el panel."})
                return
            if self.headers.get_content_type() != "application/json":
                self.send_json(415, {"error": "Se requiere contenido JSON."})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY_BYTES:
                    self.send_json(413, {"error": "Tamaño de solicitud no válido."})
                    return
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("La solicitud debe ser un objeto JSON.")
                path = urlsplit(self.path).path
                if path == "/api/scan":
                    root = payload.get("path")
                    recursive = payload.get("recursive", True)
                    if not isinstance(root, str) or not root.strip() or len(root) > 4096:
                        raise ValueError("Escribe la ruta de una carpeta válida.")
                    if not isinstance(recursive, bool):
                        raise ValueError("La opción de subcarpetas debe ser verdadera o falsa.")
                    state.scan_folder(root.strip().strip('"'), recursive)
                elif path == "/api/quarantine":
                    scan_id, ids = payload.get("scan_id"), payload.get("file_ids")
                    if (not isinstance(scan_id, str) or not isinstance(ids, list) or not ids
                            or len(ids) > 10000 or not all(isinstance(item, str) for item in ids)):
                        raise ValueError("Selecciona una o más copias del análisis actual.")
                    state.quarantine(scan_id, ids)
                elif path == "/api/restore":
                    root, operation = payload.get("root"), payload.get("operation_id")
                    if not isinstance(root, str) or not isinstance(operation, str):
                        raise ValueError("Indica una operación de cuarentena válida.")
                    state.restore(root, operation)
                else:
                    self.send_json(404, {"error": "Operación no encontrada."})
                    return
            except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
                self.send_json(400, {"error": str(exc) or "Solicitud no válida."})
                return
            self.send_json(202, {"ok": True})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server

#!/usr/bin/env python3
"""Ejecuta ArchivoClaro sin instalar paquetes externos."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
import webbrowser

from archivoclaro.demo import create_demo
from archivoclaro.network import validate_ip
from archivoclaro.server import AppState, make_server


def main() -> int:
    parser = argparse.ArgumentParser(description="ArchivoClaro: encuentra copias por su contenido y apártalas de forma reversible.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--demo", action="store_true", help="crea y analiza una carpeta de ejemplos ficticios")
    source.add_argument("--folder", help="analiza esta carpeta al iniciar el panel")
    parser.add_argument("--port", type=int, default=8765, help="puerto del panel local (por defecto: 8765)")
    parser.add_argument("--sftp-web-port", type=int, help="puerto web del servidor de archivos local")
    parser.add_argument("--sftp-port", type=int, help="puerto de transferencia SFTP local")
    parser.add_argument("--lan-ip", help="dirección del cliente LAN de SFTPGo")
    parser.add_argument("--lan-port", type=int, default=8443, help="puerto HTTPS LAN")
    parser.add_argument("--no-browser", action="store_true", help="no abre el navegador automáticamente")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("el puerto debe estar entre 1 y 65535")
    if args.folder and not Path(args.folder).expanduser().is_dir():
        parser.error("la carpeta indicada no existe o no es un directorio")
    if (args.sftp_web_port is None) != (args.sftp_port is None):
        parser.error("indica ambos puertos SFTPGo")
    if args.sftp_web_port is not None and (not args.folder or not all(1024 <= p <= 65535 for p in (args.sftp_web_port, args.sftp_port))):
        parser.error("el modo servidor requiere una carpeta y puertos válidos")
    state = AppState()
    if args.sftp_web_port is not None:
        state.server_info = {"web_port": args.sftp_web_port, "sftp_port": args.sftp_port, "root": str(Path(args.folder).expanduser().resolve())}
    if args.lan_ip:
        if state.server_info is None or not 1024 <= args.lan_port <= 65535:
            parser.error("el modo LAN requiere SFTPGo y un puerto HTTPS válido")
        try:
            ip = validate_ip(args.lan_ip)
        except ValueError as exc:
            parser.error(str(exc))
        state.server_info["lan_url"] = f"https://{ip}:{args.lan_port}/web/client"
        state.server_info["lan_ip"] = ip
    try:
        server = make_server(state, args.port)
    except OSError as exc:
        print(f"No se pudo abrir el panel: {exc}\nPrueba otro puerto: python app.py --port 8766", file=sys.stderr)
        return 1
    if args.demo:
        try:
            demo_path = create_demo()
            state.demo_path = str(demo_path)
            state.scan_folder(str(demo_path))
        except OSError as exc:
            server.server_close()
            print(f"No se pudo crear la demostración: {exc}", file=sys.stderr)
            return 1
    if args.folder:
        state.scan_folder(str(Path(args.folder).expanduser().resolve()))
    url = f"http://127.0.0.1:{args.port}"
    print(f"\nArchivoClaro 1.1\nPanel local: {url}\nTus archivos se procesan en este equipo.\nCtrl+C para cerrar.\n", flush=True)
    if state.demo_path:
        print(f"Ejemplos ficticios: {state.demo_path}\n", flush=True)
    if not args.no_browser:
        try:
            webbrowser.open(url)
        except webbrowser.Error:
            print("Abre la dirección del panel en tu navegador.", flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        print("\nCerrando ArchivoClaro...", flush=True)
    finally:
        server.server_close()
        if state.worker and state.worker.is_alive():
            print("Esperando a que termine la operación de archivos...", flush=True)
            state.worker.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Archivos de práctica independientes; nunca usa documentos del usuario."""

from pathlib import Path
import tempfile


def create_demo() -> Path:
    root = Path(tempfile.mkdtemp(prefix="ArchivoClaro-demo-")).resolve()
    contents = {
        "Documentos/apuntes.txt": ("Apuntes de Open Source: estudiar, modificar y compartir software.\n" * 1500).encode(),
        "Datos/ventas.csv": ("producto,cantidad,precio\n" + "Cuaderno,2,1.50\n" * 3600).encode(),
        "Proyecto/registro.log": ("2026-11-27 INFO Ejemplo ficticio para una demostracion local.\n" * 2400).encode(),
        "Documentos/informe.txt": b"Este informe es una version original.\n",
        "Descargas/informe.txt": b"Este informe es una version revisada.\n",
        "Documentos/LEEME.txt": "Esta carpeta contiene solo datos ficticios de ArchivoClaro.\nDos archivos llamados informe.txt tienen contenido diferente.\nLa cuarentena mueve archivos, no libera espacio.\n".encode("utf-8"),
        "Proyecto/vacio.txt": b"",
    }
    contents["Descargas/apuntes (copia).txt"] = contents["Documentos/apuntes.txt"]
    contents["Respaldo/notas del curso.txt"] = contents["Documentos/apuntes.txt"]
    contents["Respaldo/ventas-respaldo.csv"] = contents["Datos/ventas.csv"]
    contents["Descargas/log-antiguo.log"] = contents["Proyecto/registro.log"]
    for relative, content in contents.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return root

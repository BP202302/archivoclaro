"""Motor de ArchivoClaro. Solo utiliza la biblioteca estándar de Python.

Un hash identifica candidatos idénticos. Antes de apartar una copia se vuelven
a comprobar tanto esa copia como otra copia que permanecerá en sitio.
La cuarentena conserva los bytes; por tanto, no libera espacio en el disco.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import threading
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath

QUARANTINE_DIR = ".archivoclaro-quarantine"
IGNORED_DIRS = {QUARANTINE_DIR, ".git"}
BLOCK_SIZE = 1024 * 1024
MAX_MANIFEST_BYTES = 8 * 1024 * 1024
_MUTATION_LOCK = threading.RLock()
_WINDOWS_STAT = os.name == "nt"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_link(info: os.stat_result) -> bool:
    # En Windows, también se excluyen junctions y otros puntos de redirección.
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _assert_no_links(path: Path) -> None:
    """Comprueba cada componente, incluidos los directorios padre."""
    cursor = Path(path.anchor)
    for component in path.parts[1:]:
        cursor = cursor / component
        try:
            info = cursor.lstat()
        except FileNotFoundError:
            break
        if _is_link(info):
            raise ValueError(f"No se permiten enlaces simbólicos o junctions: {cursor}")


def _root_directory(value: str | Path) -> Path:
    if not str(value).strip():
        raise ValueError("Escribe la ruta de una carpeta para analizarla.")
    root = Path(os.path.abspath(os.path.expanduser(str(value))))
    _assert_no_links(root)
    if not root.is_dir():
        raise ValueError(f"La carpeta no existe o no es un directorio: {root}")
    return root


def _relative_path(root: Path, value: str, *, stored: bool = False) -> Path:
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        raise ValueError("El registro contiene una ruta no válida.")
    rel = PurePosixPath(value)
    if (
        rel.is_absolute()
        or PureWindowsPath(value).drive
        or ".." in rel.parts
        or str(rel) != value
        or not rel.parts
        or (not stored and any(part in IGNORED_DIRS for part in rel.parts))
    ):
        raise ValueError("El registro intenta usar una ruta fuera de la carpeta permitida.")
    result = root.joinpath(*rel.parts)
    _assert_no_links(result)
    return result


def _signature(info: os.stat_result) -> tuple[int, ...]:
    return (
        info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
        info.st_ctime_ns, info.st_nlink,
    )


def _path_matches_descriptor(path_info: os.stat_result, descriptor_info: os.stat_result) -> bool:
    """Compara ruta y descriptor sin mezclar significados de ctime en Windows.

    CPython #157671: lstat puede dar creation-time y fstat change-time. Se
    conserva ctime en las comprobaciones ruta/ruta y descriptor/descriptor.
    https://github.com/python/cpython/issues/157671
    """
    if not _WINDOWS_STAT:
        return _signature(path_info) == _signature(descriptor_info)
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_nlink")
    return all(getattr(path_info, field) == getattr(descriptor_info, field) for field in fields)


def _regular_info(path: Path) -> os.stat_result:
    _assert_no_links(path)
    info = path.lstat()
    if _is_link(info) or not stat.S_ISREG(info.st_mode):
        raise ValueError(f"El archivo ya no es un archivo normal: {path}")
    if info.st_nlink != 1:
        raise ValueError(f"Se omite un archivo con enlaces físicos: {path}")
    return info


def _hash_stable(path: Path, expected: tuple[int, ...] | None = None) -> str:
    """Lee por bloques y comprueba que el archivo no cambió durante la lectura."""
    before = _regular_info(path)
    signature = _signature(before)
    if expected is not None and signature != expected:
        raise ValueError(f"El archivo cambió desde el análisis. Vuelve a analizar: {path}")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as stream:
        descriptor_before = os.fstat(stream.fileno())
        if not _path_matches_descriptor(before, descriptor_before):
            raise ValueError(f"El archivo cambió antes de leerlo: {path}")
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(BLOCK_SIZE), b""):
            digest.update(block)
        if _signature(os.fstat(stream.fileno())) != _signature(descriptor_before):
            raise ValueError(f"El archivo cambió durante la lectura: {path}")
    if _signature(_regular_info(path)) != signature:
        raise ValueError(f"El archivo cambió durante la lectura: {path}")
    return digest.hexdigest()


def scan_directory(root: str | Path, recursive: bool = True) -> dict:
    """Encuentra grupos con igual tamaño y SHA-256, sin modificar archivos."""
    started = time.perf_counter()
    folder = _root_directory(root)
    scan_id = uuid.uuid4()
    result = {
        "id": str(scan_id), "root": str(folder), "created_at": _utc_now(),
        "files_scanned": 0, "files_hashed": 0, "skipped_files": 0,
        "total_bytes": 0, "duplicate_files": 0, "duplicate_groups": 0,
        "reclaimable_bytes": 0, "elapsed_seconds": 0.0, "groups": [],
        "warnings": [],
    }
    by_size: dict[int, list[dict]] = defaultdict(list)

    def warn(message: str) -> None:
        if len(result["warnings"]) < 100:
            result["warnings"].append(message)
        elif len(result["warnings"]) == 100:
            result["warnings"].append("Hay más avisos; se muestran los primeros 100.")

    def walk_error(error: OSError) -> None:
        warn(f"No se pudo leer una carpeta: {error}")

    for current, directories, filenames in os.walk(folder, topdown=True, followlinks=False, onerror=walk_error):
        current_path = Path(current)
        kept_dirs = []
        for name in sorted(directories, key=lambda item: (item.casefold(), item)):
            child = current_path / name
            if name in IGNORED_DIRS:
                continue
            try:
                _assert_no_links(child)
                kept_dirs.append(name)
            except (ValueError, OSError) as error:
                warn(str(error))
        directories[:] = kept_dirs if recursive else []
        for name in sorted(filenames, key=lambda item: (item.casefold(), item)):
            path = current_path / name
            try:
                info = _regular_info(path)
                relative = path.relative_to(folder).as_posix()
                # Estos caracteres son ambiguos en manifiestos entre plataformas.
                _relative_path(folder, relative)
                result["files_scanned"] += 1
                result["total_bytes"] += info.st_size
                if info.st_size == 0:
                    continue
                by_size[info.st_size].append({
                    "id": uuid.uuid5(scan_id, relative).hex,
                    "name": name, "relative_path": relative, "path": str(path),
                    "modified_at": datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat(),
                    "_signature": list(_signature(info)),
                })
            except (ValueError, OSError) as error:
                result["skipped_files"] += 1
                warn(str(error))

    for size, files in by_size.items():
        if len(files) < 2:
            continue
        by_hash: dict[str, list[dict]] = defaultdict(list)
        for record in files:
            try:
                digest = _hash_stable(Path(record["path"]), tuple(record["_signature"]))
                result["files_hashed"] += 1
                by_hash[digest].append(record)
            except (ValueError, OSError) as error:
                result["skipped_files"] += 1
                warn(str(error))
        for digest, matches in by_hash.items():
            if len(matches) < 2:
                continue
            matches.sort(key=lambda item: (item["relative_path"].casefold(), item["relative_path"]))
            redundant = len(matches) - 1
            result["groups"].append({
                "id": digest, "sha256": digest, "size": size,
                "reclaimable_bytes": redundant * size, "files": matches,
            })
            result["duplicate_files"] += redundant
            result["reclaimable_bytes"] += redundant * size
    result["groups"].sort(key=lambda group: (-group["reclaimable_bytes"], group["id"]))
    result["duplicate_groups"] = len(result["groups"])
    result["elapsed_seconds"] = round(time.perf_counter() - started, 4)
    return result


def _mkdir_safe(folder: Path, *, mode: int = 0o777) -> None:
    _assert_no_links(folder)
    folder.mkdir(mode=mode, parents=True, exist_ok=True)
    _assert_no_links(folder)
    if not folder.is_dir():
        raise ValueError(f"No es una carpeta: {folder}")


def _write_manifest(path: Path, manifest: dict) -> None:
    _assert_no_links(path)
    temporary = path.with_name(f".manifest-{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(manifest, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        _assert_no_links(path)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _move_without_overwrite(source: Path, destination: Path, digest: str, size: int) -> None:
    """Copia a un destino exclusivo, verifica y solo entonces retira el origen.

    Esta estrategia funciona también entre distintos sistemas de archivos y
    necesita espacio temporal para una copia. Nunca sustituye un destino.
    """
    before = _regular_info(source)
    if before.st_size != size:
        raise ValueError(f"El tamaño del archivo cambió: {source}")
    _mkdir_safe(destination.parent)
    _assert_no_links(destination)
    source_flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    created_identity = None
    completed = False
    try:
        with os.fdopen(os.open(source, source_flags), "rb") as origin:
            descriptor_before = os.fstat(origin.fileno())
            if not _path_matches_descriptor(before, descriptor_before):
                raise ValueError(f"El archivo cambió antes de apartarlo: {source}")
            target_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
            with os.fdopen(os.open(destination, target_flags, 0o600), "wb") as target:
                created = os.fstat(target.fileno())
                created_identity = (created.st_dev, created.st_ino)
                copied_hash = hashlib.sha256()
                for block in iter(lambda: origin.read(BLOCK_SIZE), b""):
                    copied_hash.update(block)
                    target.write(block)
                target.flush()
                os.fsync(target.fileno())
            if copied_hash.hexdigest() != digest:
                raise ValueError(f"El contenido cambió antes de apartarlo: {source}")
            if _signature(os.fstat(origin.fileno())) != _signature(descriptor_before):
                raise ValueError(f"El archivo cambió durante la copia: {source}")
        if _hash_stable(destination) != digest or _signature(_regular_info(source)) != _signature(before):
            raise ValueError(f"La verificación de la copia falló: {source}")
        os.utime(destination, ns=(before.st_atime_ns, before.st_mtime_ns))
        if os.name != "nt":
            os.chmod(destination, stat.S_IMODE(before.st_mode))
        # Volvemos a comprobar los padres y el origen justo antes de retirarlo.
        if _signature(_regular_info(source)) != _signature(before):
            raise ValueError(f"El archivo cambió antes de terminar: {source}")
        source.unlink()
        completed = True
    finally:
        if not completed and created_identity is not None:
            try:
                info = destination.lstat()
                if (info.st_dev, info.st_ino) == created_identity and not _is_link(info):
                    destination.unlink()
            except FileNotFoundError:
                pass


def _summary(manifest: dict) -> dict:
    completed = [entry for entry in manifest["entries"] if entry["state"] in {"moved", "restored"}]
    return {
        "id": manifest["id"], "root": manifest["root"],
        "created_at": manifest["created_at"], "status": manifest["status"],
        "moved_files": len(completed), "moved_bytes": sum(entry["size"] for entry in completed),
    }


def _verify_record(root: Path, record: dict, digest: str, size: int) -> Path:
    path = _relative_path(root, record["relative_path"])
    expected = tuple(record.get("_signature", ()))
    if len(expected) != 6:
        raise ValueError("El análisis está incompleto. Vuelve a analizar la carpeta.")
    if _hash_stable(path, expected) != digest or path.stat().st_size != size:
        raise ValueError(f"El contenido cambió. Vuelve a analizar la carpeta: {path}")
    return path


def quarantine_files(scan: dict, selected_ids: list[str]) -> dict:
    """Aparta únicamente copias seleccionadas, conservando otra copia verificada."""
    with _MUTATION_LOCK:
        if not isinstance(selected_ids, list) or not selected_ids or any(not isinstance(item, str) for item in selected_ids):
            raise ValueError("Selecciona al menos una copia para apartarla.")
        if len(set(selected_ids)) != len(selected_ids):
            raise ValueError("La selección contiene archivos repetidos.")
        root = _root_directory(scan["root"])
        selected = set(selected_ids)
        known_ids = {record["id"] for group in scan["groups"] for record in group["files"]}
        if not selected.issubset(known_ids):
            raise ValueError("La selección no pertenece al último análisis. Vuelve a analizar.")
        plans = []
        for group in scan["groups"]:
            chosen = [record for record in group["files"] if record["id"] in selected]
            if not chosen:
                continue
            keepers = [record for record in group["files"] if record["id"] not in selected]
            if not keepers:
                raise ValueError("Debes conservar al menos un archivo de cada grupo.")
            keeper = keepers[0]
            _verify_record(root, keeper, group["sha256"], group["size"])
            for record in chosen:
                _verify_record(root, record, group["sha256"], group["size"])
                plans.append((group, record, keeper))

        operation_id = str(uuid.uuid4())
        operation_dir = root / QUARANTINE_DIR / operation_id
        _mkdir_safe(operation_dir, mode=0o700)
        manifest_path = operation_dir / "manifest.json"
        manifest = {
            "version": 1, "id": operation_id, "root": str(root), "created_at": _utc_now(),
            "status": "preparing", "entries": [
                {"original": record["relative_path"], "stored": f"files/{record['relative_path']}",
                 "sha256": group["sha256"], "size": group["size"], "state": "pending"}
                for group, record, keeper in plans
            ],
        }
        _write_manifest(manifest_path, manifest)
        try:
            for (group, record, keeper), entry in zip(plans, manifest["entries"]):
                _verify_record(root, keeper, group["sha256"], group["size"])
                source = _verify_record(root, record, group["sha256"], group["size"])
                destination = _relative_path(operation_dir, entry["stored"], stored=True)
                _move_without_overwrite(source, destination, entry["sha256"], entry["size"])
                entry["state"] = "moved"
                _write_manifest(manifest_path, manifest)
            manifest["status"] = "quarantined"
            _write_manifest(manifest_path, manifest)
        except (OSError, ValueError) as original_error:
            rollback_errors = []
            for entry in reversed(manifest["entries"]):
                try:
                    source = _relative_path(root, entry["original"])
                    stored = _relative_path(operation_dir, entry["stored"], stored=True)
                    if stored.exists():
                        if source.exists():
                            raise ValueError(f"Ya existe un archivo en el destino de recuperación: {source}")
                        _move_without_overwrite(stored, source, entry["sha256"], entry["size"])
                        entry["state"] = "restored"
                    elif entry["state"] == "moved":
                        raise ValueError(f"No se encuentra la copia apartada para recuperar: {stored}")
                except (OSError, ValueError) as rollback_error:
                    rollback_errors.append(str(rollback_error))
            manifest["status"] = "partial" if rollback_errors else "rolled_back"
            try:
                _write_manifest(manifest_path, manifest)
            except (OSError, ValueError):
                pass  # El diario previo sigue permitiendo inspeccionar/recuperar.
            suffix = " Revisa la cuarentena para restaurar lo pendiente." if rollback_errors else " Se revirtieron los movimientos completados."
            raise ValueError(f"No se pudo completar la operación: {original_error}.{suffix}") from original_error
        return _summary(manifest)


def _read_manifest(root: Path, operation_id: str) -> tuple[Path, dict]:
    try:
        if str(uuid.UUID(operation_id)) != operation_id:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ValueError("El identificador de la operación no es válido.") from None
    operation_dir = root / QUARANTINE_DIR / operation_id
    path = operation_dir / "manifest.json"
    _assert_no_links(path)
    info = _regular_info(path)
    if info.st_size > MAX_MANIFEST_BYTES:
        raise ValueError("El registro de cuarentena es demasiado grande.")
    with path.open(encoding="utf-8") as stream:
        manifest = json.load(stream)
    if not isinstance(manifest, dict) or manifest.get("version") != 1 or manifest.get("id") != operation_id or manifest.get("root") != str(root):
        raise ValueError("El registro de cuarentena no corresponde a esta carpeta.")
    if not isinstance(manifest.get("created_at"), str) or manifest.get("status") not in {"preparing", "quarantined", "restoring", "restored", "partial", "rolled_back"}:
        raise ValueError("El registro de cuarentena tiene un estado no válido.")
    entries = manifest.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ValueError("El registro de cuarentena no contiene archivos válidos.")
    originals = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("El registro de cuarentena contiene una entrada no válida.")
        original = entry.get("original")
        _relative_path(root, original)
        if original in originals or entry.get("stored") != f"files/{original}":
            raise ValueError("El registro de cuarentena contiene rutas no válidas o repetidas.")
        originals.add(original)
        _relative_path(operation_dir, entry["stored"], stored=True)
        if (
            not isinstance(entry.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
            or type(entry.get("size")) is not int
            or entry["size"] <= 0
            or entry.get("state") not in {"pending", "moved", "restored"}
        ):
            raise ValueError("El registro de cuarentena contiene datos de archivo no válidos.")
    return operation_dir, manifest


def list_quarantines(root: str | Path) -> list[dict]:
    """Lista operaciones válidas; los manifiestos dañados nunca se ejecutan."""
    folder = _root_directory(root)
    quarantine = folder / QUARANTINE_DIR
    _assert_no_links(quarantine)
    if not quarantine.exists():
        return []
    records = []
    for operation in quarantine.iterdir():
        try:
            _, manifest = _read_manifest(folder, operation.name)
            records.append(_summary(manifest))
        except (ValueError, OSError, UnicodeError):
            continue
    return sorted(records, key=lambda item: (item["created_at"], item["id"]), reverse=True)


def restore_quarantine(root: str | Path, operation_id: str) -> dict:
    """Restaura los archivos originales, sin sobrescribir nada existente."""
    with _MUTATION_LOCK:
        folder = _root_directory(root)
        operation_dir, manifest = _read_manifest(folder, operation_id)
        plans = []
        for entry in manifest["entries"]:
            original = _relative_path(folder, entry["original"])
            stored = _relative_path(operation_dir, entry["stored"], stored=True)
            if original.exists() and stored.exists():
                raise ValueError(f"Ya existe un archivo en el destino. Muévelo o renómbralo antes de restaurar: {original}")
            if stored.exists():
                if _hash_stable(stored) != entry["sha256"] or stored.stat().st_size != entry["size"]:
                    raise ValueError(f"El archivo en cuarentena fue modificado; no se restauró: {stored}")
                plans.append((entry, stored, original))
            elif original.exists():
                if _hash_stable(original) != entry["sha256"] or original.stat().st_size != entry["size"]:
                    raise ValueError(f"El archivo original cambió; revisa esta operación: {original}")
                entry["state"] = "restored"
            else:
                raise ValueError(f"No se encuentra el original ni su copia en cuarentena: {entry['original']}")
        manifest["status"] = "restoring"
        manifest_path = operation_dir / "manifest.json"
        _write_manifest(manifest_path, manifest)
        restored_count = 0
        try:
            for entry, stored, original in plans:
                _move_without_overwrite(stored, original, entry["sha256"], entry["size"])
                entry["state"] = "restored"
                restored_count += 1
                _write_manifest(manifest_path, manifest)
            manifest["status"] = "restored"
            _write_manifest(manifest_path, manifest)
        except (ValueError, OSError) as error:
            manifest["status"] = "partial"
            try:
                _write_manifest(manifest_path, manifest)
            except (OSError, ValueError):
                pass
            raise ValueError(f"La restauración quedó pendiente: {error}. Puedes reintentar después de corregir el problema.") from error
        result = _summary(manifest)
        result["restored_files"] = restored_count
        return result

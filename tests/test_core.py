"""Casos funcionales y de protección de archivos, sin acceso a internet."""

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from archivoclaro import core


class ArchivoClaroTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def write(self, name, content=b"contenido compartido\n"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def duplicates(self, count=2):
        for index in range(count):
            self.write(f"documento-{index}.txt")
        return core.scan_directory(self.root)

    def manifest_path(self, operation):
        return self.root / core.QUARANTINE_DIR / operation["id"] / "manifest.json"

    def stored_path(self, operation, relative):
        return self.root / core.QUARANTINE_DIR / operation["id"] / "files" / relative

    def test_find_identical_content_with_different_names(self):
        self.write("a.txt", b"same")
        self.write("nested/otra-extension.csv", b"same")
        self.write("nested/a.txt", b"diff")
        scan = core.scan_directory(self.root)
        self.assertEqual(scan["files_scanned"], 3)
        self.assertEqual(scan["duplicate_groups"], 1)
        self.assertEqual(scan["duplicate_files"], 1)
        self.assertEqual(scan["reclaimable_bytes"], 4)
        self.assertEqual([file["relative_path"] for file in scan["groups"][0]["files"]], ["a.txt", "nested/otra-extension.csv"])

    def test_same_size_is_not_enough_to_be_duplicate(self):
        self.write("one.txt", b"one!")
        self.write("two.txt", b"two!")
        scan = core.scan_directory(self.root)
        self.assertEqual(scan["files_hashed"], 2)
        self.assertEqual(scan["groups"], [])

    def test_hash_only_repeated_nonempty_sizes(self):
        self.write("a", b"equal")
        self.write("b", b"equal")
        self.write("unique", b"unique file size")
        self.write("empty-a", b"")
        self.write("empty-b", b"")
        with mock.patch.object(core, "_hash_stable", wraps=core._hash_stable) as hash_file:
            scan = core.scan_directory(self.root)
        self.assertEqual(hash_file.call_count, 2)
        self.assertEqual(scan["duplicate_files"], 1)

    def test_nonrecursive_scan(self):
        self.write("a")
        self.write("nested/b")
        self.assertEqual(core.scan_directory(self.root, recursive=False)["duplicate_files"], 0)

    def test_git_and_quarantine_are_excluded(self):
        self.write("a")
        self.write(".git/b")
        self.write(f"{core.QUARANTINE_DIR}/c")
        self.assertEqual(core.scan_directory(self.root)["files_scanned"], 1)

    def test_quarantine_and_restore_preserve_content_and_mtime(self):
        scan = self.duplicates()
        selected = scan["groups"][0]["files"][1]
        original = Path(selected["path"])
        original_bytes = original.read_bytes()
        original_mtime = original.stat().st_mtime_ns
        operation = core.quarantine_files(scan, [selected["id"]])
        self.assertFalse(original.exists())
        self.assertTrue(Path(scan["groups"][0]["files"][0]["path"]).exists())
        self.assertEqual(operation["moved_files"], 1)
        self.assertEqual(operation["status"], "quarantined")
        self.assertEqual(core.scan_directory(self.root)["duplicate_files"], 0)
        self.assertEqual(core.list_quarantines(self.root)[0]["id"], operation["id"])
        restored = core.restore_quarantine(self.root, operation["id"])
        self.assertEqual(restored["status"], "restored")
        self.assertEqual(restored["restored_files"], 1)
        self.assertEqual(original.read_bytes(), original_bytes)
        self.assertEqual(original.stat().st_mtime_ns, original_mtime)
        self.assertEqual(core.scan_directory(self.root)["duplicate_files"], 1)

    def test_cannot_move_all_copies(self):
        scan = self.duplicates()
        selected = [record["id"] for record in scan["groups"][0]["files"]]
        with self.assertRaisesRegex(ValueError, "conservar"):
            core.quarantine_files(scan, selected)
        self.assertTrue(all(Path(record["path"]).exists() for record in scan["groups"][0]["files"]))

    @unittest.skipIf(os.name == "nt", "Los permisos POSIX no se aplican a Windows.")
    def test_quarantine_and_restore_preserve_posix_permissions(self):
        self.write("keep.sh", b"#!/bin/sh\necho hello\n")
        original = self.write("copy.sh", b"#!/bin/sh\necho hello\n")
        original.chmod(0o750)
        scan = core.scan_directory(self.root)
        selected = next(record for record in scan["groups"][0]["files"] if record["name"] == "copy.sh")
        operation = core.quarantine_files(scan, [selected["id"]])
        stored = self.stored_path(operation, "copy.sh")
        self.assertEqual(stat.S_IMODE(stored.stat().st_mode), 0o750)
        core.restore_quarantine(self.root, operation["id"])
        self.assertEqual(stat.S_IMODE(original.stat().st_mode), 0o750)

    @unittest.skipIf(os.name == "nt", "Los permisos POSIX no se aplican a Windows.")
    def test_quarantine_directory_is_private(self):
        scan = self.duplicates()
        selected = scan["groups"][0]["files"][1]
        operation = core.quarantine_files(scan, [selected["id"]])
        operation_dir = self.manifest_path(operation).parent
        self.assertEqual(stat.S_IMODE(operation_dir.stat().st_mode) & 0o077, 0)

    def test_unknown_or_repeated_selection_is_rejected(self):
        scan = self.duplicates()
        with self.assertRaises(ValueError):
            core.quarantine_files(scan, ["not-in-scan"])
        file_id = scan["groups"][0]["files"][1]["id"]
        with self.assertRaises(ValueError):
            core.quarantine_files(scan, [file_id, file_id])

    def test_changed_selected_file_is_rejected_before_moving(self):
        scan = self.duplicates()
        selected = scan["groups"][0]["files"][1]
        Path(selected["path"]).write_bytes(b"changed after scanning")
        with self.assertRaisesRegex(ValueError, "cambi"):
            core.quarantine_files(scan, [selected["id"]])
        self.assertTrue(Path(selected["path"]).exists())

    def test_changed_keeper_is_rejected_before_moving(self):
        scan = self.duplicates()
        keeper, selected = scan["groups"][0]["files"]
        Path(keeper["path"]).write_bytes(b"changed keeper")
        with self.assertRaisesRegex(ValueError, "cambi"):
            core.quarantine_files(scan, [selected["id"]])
        self.assertTrue(Path(selected["path"]).exists())

    def test_restore_never_overwrites_original(self):
        scan = self.duplicates()
        selected = scan["groups"][0]["files"][1]
        operation = core.quarantine_files(scan, [selected["id"]])
        original = Path(selected["path"])
        original.write_bytes(b"new valuable content")
        with self.assertRaisesRegex(ValueError, "Ya existe"):
            core.restore_quarantine(self.root, operation["id"])
        self.assertEqual(original.read_bytes(), b"new valuable content")
        self.assertTrue(self.stored_path(operation, selected["relative_path"]).exists())

    def test_modified_quarantine_is_not_restored(self):
        scan = self.duplicates()
        selected = scan["groups"][0]["files"][1]
        operation = core.quarantine_files(scan, [selected["id"]])
        stored = self.stored_path(operation, selected["relative_path"])
        stored.write_bytes(b"modified in quarantine")
        with self.assertRaisesRegex(ValueError, "modificado"):
            core.restore_quarantine(self.root, operation["id"])
        self.assertFalse(Path(selected["path"]).exists())
        self.assertTrue(stored.exists())

    def test_symlinks_are_not_followed(self):
        target = self.write("real/file.txt")
        try:
            (self.root / "linked-file").symlink_to(target)
            (self.root / "linked-directory").symlink_to(target.parent, target_is_directory=True)
        except OSError:
            self.skipTest("El sistema no permite crear enlaces simbólicos.")
        scan = core.scan_directory(self.root)
        self.assertEqual(scan["files_scanned"], 1)
        self.assertEqual(scan["duplicate_files"], 0)
        self.assertGreaterEqual(len(scan["warnings"]), 1)
        with self.assertRaises(ValueError):
            core.scan_directory(self.root / "linked-directory")

    def test_replaced_parent_symlink_is_rejected(self):
        self.write("folder/a.txt")
        self.write("keeper.txt")
        scan = core.scan_directory(self.root)
        selected = next(record for record in scan["groups"][0]["files"] if record["relative_path"].startswith("folder/"))
        old_folder = self.root / "folder"
        old_folder.rename(self.root / "renamed")
        try:
            old_folder.symlink_to(self.root / "renamed", target_is_directory=True)
        except OSError:
            self.skipTest("El sistema no permite crear enlaces simbólicos.")
        with self.assertRaisesRegex(ValueError, "enlaces"):
            core.quarantine_files(scan, [selected["id"]])
        self.assertTrue((self.root / "renamed/a.txt").exists())

    def test_hardlinks_are_skipped(self):
        first = self.write("first.txt")
        try:
            os.link(first, self.root / "hardlink.txt")
        except OSError:
            self.skipTest("El sistema no permite crear enlaces físicos.")
        scan = core.scan_directory(self.root)
        self.assertEqual(scan["duplicate_files"], 0)
        self.assertEqual(scan["skipped_files"], 2)

    def test_manifest_path_traversal_is_rejected(self):
        scan = self.duplicates()
        selected = scan["groups"][0]["files"][1]
        operation = core.quarantine_files(scan, [selected["id"]])
        path = self.manifest_path(operation)
        manifest = json.loads(path.read_text())
        manifest["entries"][0]["original"] = "../outside.txt"
        manifest["entries"][0]["stored"] = "files/../outside.txt"
        path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "ruta"):
            core.restore_quarantine(self.root, operation["id"])
        self.assertTrue(self.stored_path(operation, selected["relative_path"]).exists())

    def test_manifest_stored_path_must_match_original(self):
        scan = self.duplicates()
        selected = scan["groups"][0]["files"][1]
        operation = core.quarantine_files(scan, [selected["id"]])
        path = self.manifest_path(operation)
        manifest = json.loads(path.read_text())
        manifest["entries"][0]["stored"] = "files/something-else.txt"
        path.write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            core.restore_quarantine(self.root, operation["id"])

    def test_operation_id_traversal_is_rejected(self):
        with self.assertRaises(ValueError):
            core.restore_quarantine(self.root, "../../outside")

    def test_restore_recovers_pending_journal_after_completed_move(self):
        scan = self.duplicates()
        selected = scan["groups"][0]["files"][1]
        operation = core.quarantine_files(scan, [selected["id"]])
        path = self.manifest_path(operation)
        manifest = json.loads(path.read_text())
        manifest["status"] = "preparing"
        manifest["entries"][0]["state"] = "pending"
        path.write_text(json.dumps(manifest))
        restored = core.restore_quarantine(self.root, operation["id"])
        self.assertEqual(restored["restored_files"], 1)
        self.assertTrue(Path(selected["path"]).exists())

    def test_failure_on_second_move_rolls_back_first(self):
        scan = self.duplicates(count=3)
        selected = [record["id"] for record in scan["groups"][0]["files"][1:]]
        move = core._move_without_overwrite
        calls = 0

        def fail_second(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated disk error")
            return move(*args, **kwargs)

        with mock.patch.object(core, "_move_without_overwrite", side_effect=fail_second):
            with self.assertRaisesRegex(ValueError, "revirtieron"):
                core.quarantine_files(scan, selected)
        self.assertTrue(all(Path(record["path"]).exists() for record in scan["groups"][0]["files"]))
        self.assertEqual(core.list_quarantines(self.root)[0]["status"], "rolled_back")

    def test_move_itself_never_overwrites_existing_destination(self):
        source = self.write("source.txt")
        target = self.write("destination.txt", b"do not replace")
        digest = core._hash_stable(source)
        with self.assertRaises(FileExistsError):
            core._move_without_overwrite(source, target, digest, source.stat().st_size)
        self.assertEqual(target.read_bytes(), b"do not replace")
        self.assertTrue(source.exists())

    def test_restore_is_idempotent(self):
        scan = self.duplicates()
        selected = scan["groups"][0]["files"][1]
        operation = core.quarantine_files(scan, [selected["id"]])
        core.restore_quarantine(self.root, operation["id"])
        repeated = core.restore_quarantine(self.root, operation["id"])
        self.assertEqual(repeated["status"], "restored")
        self.assertEqual(repeated["restored_files"], 0)

    def test_empty_or_nonexistent_root_is_rejected(self):
        with self.assertRaises(ValueError):
            core.scan_directory("")
        with self.assertRaises(ValueError):
            core.scan_directory(self.root / "missing")

    @staticmethod
    def changed_stat(info, **changes):
        fields = {name: getattr(info, name) for name in dir(info) if name.startswith("st_")}
        fields.update(changes)
        return SimpleNamespace(**fields)

    def test_windows_stat_and_fstat_ctime_can_differ_through_full_workflow(self):
        # Reproduce CPython #157671 en cualquier sistema: ctime de ruta y de
        # descriptor difieren, pero cada método devuelve un valor estable.
        self.write("one.txt")
        self.write("two.txt")
        real_fstat = os.fstat

        def descriptor_change_time(fd):
            info = real_fstat(fd)
            return self.changed_stat(info, st_ctime_ns=info.st_ctime_ns + 1000000)

        with mock.patch.object(core, "_WINDOWS_STAT", True), mock.patch.object(core.os, "fstat", side_effect=descriptor_change_time):
            scan = core.scan_directory(self.root)
            self.assertEqual(scan["duplicate_files"], 1)
            selected = scan["groups"][0]["files"][1]
            operation = core.quarantine_files(scan, [selected["id"]])
            self.assertFalse(Path(selected["path"]).exists())
            core.restore_quarantine(self.root, operation["id"])
            self.assertEqual(Path(selected["path"]).read_bytes(), b"contenido compartido\n")

    def test_windows_descriptor_ctime_changes_during_read_are_rejected(self):
        path = self.write("one.txt")
        real_fstat = os.fstat
        calls = 0

        def changing_descriptor(fd):
            nonlocal calls
            calls += 1
            info = real_fstat(fd)
            return self.changed_stat(info, st_ctime_ns=info.st_ctime_ns + 1000000 + calls)

        with mock.patch.object(core, "_WINDOWS_STAT", True), mock.patch.object(core.os, "fstat", side_effect=changing_descriptor):
            with self.assertRaisesRegex(ValueError, "durante la lectura"):
                core._hash_stable(path)

    def test_windows_path_ctime_changes_during_read_are_rejected(self):
        path = self.write("one.txt")
        real_info = core._regular_info
        calls = 0

        def changing_path(item):
            nonlocal calls
            calls += 1
            info = real_info(item)
            return self.changed_stat(info, st_ctime_ns=info.st_ctime_ns + calls)

        with mock.patch.object(core, "_WINDOWS_STAT", True), mock.patch.object(core, "_regular_info", side_effect=changing_path):
            with self.assertRaisesRegex(ValueError, "durante la lectura"):
                core._hash_stable(path)

    def test_windows_path_and_descriptor_other_fields_must_match(self):
        path = self.write("one.txt")
        real_fstat = os.fstat
        for field in ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_nlink"):
            with self.subTest(field=field):
                def mismatch(fd):
                    info = real_fstat(fd)
                    return self.changed_stat(info, **{field: getattr(info, field) + 1})
                with mock.patch.object(core, "_WINDOWS_STAT", True), mock.patch.object(core.os, "fstat", side_effect=mismatch):
                    with self.assertRaisesRegex(ValueError, "antes de leerlo"):
                        core._hash_stable(path)

    def test_windows_descriptor_ctime_changes_during_copy_preserve_source(self):
        source = self.write("source.txt")
        destination = self.root / "copied.txt"
        digest = core._hash_stable(source)
        real_fstat = os.fstat
        calls_by_fd = {}

        def changing_descriptor(fd):
            calls_by_fd[fd] = calls_by_fd.get(fd, 0) + 1
            info = real_fstat(fd)
            return self.changed_stat(info, st_ctime_ns=info.st_ctime_ns + 1000000 + calls_by_fd[fd])

        with mock.patch.object(core, "_WINDOWS_STAT", True), mock.patch.object(core.os, "fstat", side_effect=changing_descriptor):
            with self.assertRaisesRegex(ValueError, "durante la copia"):
                core._move_without_overwrite(source, destination, digest, source.stat().st_size)
        self.assertTrue(source.exists())
        self.assertFalse(destination.exists())


if __name__ == "__main__":
    unittest.main()

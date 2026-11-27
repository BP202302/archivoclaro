"""Pruebas reales de la API local y de sus límites de acceso."""

import csv
import http.client
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest

from archivoclaro.core import scan_directory
from archivoclaro.server import AppState, export_csv, make_server


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "a.txt").write_text("contenido duplicado", encoding="utf-8")
        (self.root / "b.txt").write_text("contenido duplicado", encoding="utf-8")
        (self.root / "unico.txt").write_text("contenido propio", encoding="utf-8")
        self.state = AppState()
        self.server = make_server(self.state, 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        self.thread.start()

    def tearDown(self):
        if self.state.worker:
            self.state.worker.join(timeout=5)
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.temporary.cleanup()

    def request(self, method, path, payload=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        final_headers = {}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            final_headers["Content-Type"] = "application/json"
        final_headers.update(headers or {})
        connection.request(method, path, body=body, headers=final_headers)
        response = connection.getresponse()
        result = response.status, response.read(), dict(response.getheaders())
        connection.close()
        return result

    def post(self, path, payload):
        return self.request("POST", path, payload, {"X-ArchivoClaro-Token": self.state.token})

    def finish_job(self):
        self.assertIsNotNone(self.state.worker)
        self.state.worker.join(timeout=5)
        self.assertFalse(self.state.worker.is_alive())
        snapshot = self.state.snapshot()
        self.assertEqual(snapshot["status"], "ready", snapshot["error"])
        return snapshot

    def test_scan_quarantine_restore_and_csv(self):
        status, _, _ = self.post("/api/scan", {"path": str(self.root), "recursive": True})
        self.assertEqual(status, 202)
        snapshot = self.finish_job()
        scan = snapshot["scan"]
        self.assertEqual(scan["duplicate_groups"], 1)
        status, content, headers = self.request("GET", "/api/export.csv")
        self.assertEqual(status, 200)
        rows = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 3)
        self.assertIn("attachment", headers["Content-Disposition"])
        selected = scan["groups"][0]["files"][1]
        status, _, _ = self.post("/api/quarantine", {"scan_id": scan["id"], "file_ids": [selected["id"]]})
        self.assertEqual(status, 202)
        snapshot = self.finish_job()
        self.assertEqual(snapshot["scan"]["duplicate_files"], 0)
        self.assertFalse(Path(selected["path"]).exists())
        operation = snapshot["history"][0]
        status, _, _ = self.post("/api/restore", {"root": str(self.root), "operation_id": operation["id"]})
        self.assertEqual(status, 202)
        snapshot = self.finish_job()
        self.assertEqual(snapshot["scan"]["duplicate_files"], 1)
        self.assertEqual(Path(selected["path"]).read_text(encoding="utf-8"), "contenido duplicado")

    def test_rejects_post_without_token(self):
        status, _, _ = self.request("POST", "/api/scan", {"path": str(self.root)})
        self.assertEqual(status, 403)
        self.assertEqual(self.state.status, "idle")

    def test_rejects_external_origin_even_with_token(self):
        status, _, _ = self.request("POST", "/api/scan", {"path": str(self.root)}, {
            "Origin": "https://external.invalid", "X-ArchivoClaro-Token": self.state.token})
        self.assertEqual(status, 403)

    def test_rejects_rebinding_host(self):
        status, _, _ = self.request("GET", "/api/state", headers={"Host": "external.invalid"})
        self.assertEqual(status, 403)

    def test_rejects_cross_site_read(self):
        status, _, _ = self.request("GET", "/api/state", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(status, 403)

    def test_state_does_not_set_permissive_cors(self):
        status, content, headers = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(content)["status"], "idle")
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertIn("no-store", headers["Cache-Control"])

    def test_invalid_recursive_type_is_rejected(self):
        status, _, _ = self.post("/api/scan", {"path": str(self.root), "recursive": "false"})
        self.assertEqual(status, 400)

    def test_stale_scan_id_is_rejected(self):
        self.state.scan_folder(str(self.root))
        snapshot = self.finish_job()
        selected = snapshot["scan"]["groups"][0]["files"][1]
        status, _, _ = self.post("/api/quarantine", {"scan_id": "old", "file_ids": [selected["id"]]})
        self.assertEqual(status, 400)
        self.assertTrue(Path(selected["path"]).exists())

    def test_restore_only_applies_to_current_folder(self):
        self.state.scan_folder(str(self.root))
        self.finish_job()
        status, _, _ = self.post("/api/restore", {"root": str(self.root.parent), "operation_id": "bad"})
        self.assertEqual(status, 400)

    def test_no_arbitrary_file_read(self):
        for path in ("/../app.py", "/archivoclaro/core.py", "/%2e%2e/app.py"):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 404)

    def test_export_requires_scan(self):
        self.assertEqual(self.request("GET", "/api/export.csv")[0], 409)

    def test_changed_source_is_reported_without_moving_files(self):
        self.state.scan_folder(str(self.root))
        scan = self.finish_job()["scan"]
        selected = scan["groups"][0]["files"][1]
        Path(selected["path"]).write_text("modificado", encoding="utf-8")
        self.post("/api/quarantine", {"scan_id": scan["id"], "file_ids": [selected["id"]]})
        self.state.worker.join(timeout=5)
        self.assertEqual(self.state.status, "error")
        self.assertIn("cambi", self.state.error.lower())
        self.assertTrue(Path(selected["path"]).exists())


class ReportTests(unittest.TestCase):
    def test_csv_does_not_turn_a_filename_into_a_formula(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder / "=SUM(1).txt").write_bytes(b"igual")
            (folder / "copia.txt").write_bytes(b"igual")
            rows = list(csv.reader(io.StringIO(export_csv(scan_directory(folder)).decode("utf-8-sig"))))
            self.assertTrue(any(row[3].startswith("'=SUM") for row in rows[1:]))

    def test_only_one_job_runs_at_a_time(self):
        state = AppState()
        release = threading.Event()
        state.start("scanning", lambda: release.wait(timeout=2))
        try:
            with self.assertRaisesRegex(ValueError, "operación en curso"):
                state.scan_folder("does-not-matter")
        finally:
            release.set()
            state.worker.join(timeout=3)


if __name__ == "__main__":
    unittest.main()

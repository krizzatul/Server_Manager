import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import auth, metrics
from app.main import app


class HistoryApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db = patch.object(metrics, "DB", Path(self.tmp.name) / "metrics.sqlite3")
        db.start()
        self.addCleanup(db.stop)
        self.client = TestClient(app, base_url="https://testserver")
        self.addCleanup(self.client.close)
        self.token = auth.create_session("test", "127.0.0.1")
        self.addCleanup(auth.destroy_session, self.token)

    def login(self):
        self.client.cookies.set(auth.SESSION_COOKIE, self.token)

    def test_requires_session(self):
        self.assertEqual(self.client.get("/api/history/persistent").status_code, 401)

    def test_invalid_session(self):
        self.client.cookies.set(auth.SESSION_COOKIE, "invalid")
        self.assertEqual(self.client.get("/api/history/persistent").status_code, 401)

    def test_authenticated_history(self):
        self.login()
        response = self.client.get("/api/history/persistent?hours=24")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"t": [], **{k: [] for k in metrics.KEYS}})
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_invalid_period(self):
        self.login()
        self.assertEqual(self.client.get("/api/history/persistent?hours=2").status_code, 400)
        self.assertEqual(self.client.get("/api/history/persistent?hours=abc").status_code, 422)

    def test_revoked_session(self):
        self.login()
        auth.destroy_session(self.token)
        self.assertEqual(self.client.get("/api/history/persistent").status_code, 401)

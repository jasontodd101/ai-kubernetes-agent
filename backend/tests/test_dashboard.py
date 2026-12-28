import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.services.supabase import require_user


class DashboardTests(unittest.TestCase):
    def test_auth_required(self):
        client = TestClient(app)
        self.assertEqual(client.post("/investigate").status_code, 401)
        self.assertEqual(client.post("/investigate/stream").status_code, 401)
        self.assertEqual(client.get("/history").status_code, 401)

    def test_stream_progress(self):
        def run(settings, user, namespace, progress, context=None):
            progress("pods")
            progress("ai")
            return {"status": "success", "diagnosis": None}
        app.dependency_overrides[require_user] = lambda: {"id": "test", "token": "test"}
        try:
            with patch("app.api.investigation.run_investigation", side_effect=run):
                response = TestClient(app).post("/investigate/stream", json={"namespace": "default"})
            self.assertEqual(response.status_code, 200)
            self.assertIn("event: progress", response.text)
            self.assertIn('"step": "pods"', response.text)
            self.assertIn("event: result", response.text)
        finally:
            app.dependency_overrides.clear()

    def test_invalid_namespace(self):
        app.dependency_overrides[require_user] = lambda: {"id": "test", "token": "test"}
        try:
            self.assertEqual(TestClient(app).post("/investigate", json={"namespace": "--bad"}).status_code, 422)
        finally:
            app.dependency_overrides.clear()

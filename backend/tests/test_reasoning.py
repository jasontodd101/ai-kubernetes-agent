import json
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.ai.client import OpenRouterClient, ReasoningError
from app.ai.prompt import build_messages, redact
from app.main import app
from app.services.supabase import require_user

DIAGNOSIS = {
    "root_cause": "Missing DATABASE_URL",
    "explanation": "Startup logs report a missing variable.",
    "fix": "Configure the deployment environment.",
    "kubectl_commands": ["kubectl get deployment api"],
    "prevention": "Validate required configuration at startup.",
    "confidence": 92,
    "confidence_reason": "The logs explicitly identify the missing variable.",
}


class ReasoningTests(unittest.TestCase):
    def test_structured_response(self):
        def handler(request):
            payload = json.loads(request.content)
            self.assertEqual(request.headers["Authorization"], "Bearer test-key")
            self.assertEqual(payload["response_format"]["type"], "json_schema")
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(DIAGNOSIS)}}]})

        client = OpenRouterClient("test-key", "test-model", httpx.MockTransport(handler))
        self.assertEqual(client.diagnose({"pods": {}}).confidence, 92)

    def test_invalid_response(self):
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
            "choices": [{"message": {"content": '{"confidence": 200}'}}]}))
        with self.assertRaises(ReasoningError):
            OpenRouterClient("key", "model", transport).diagnose({})

    def test_missing_configuration(self):
        with self.assertRaisesRegex(ReasoningError, "Configure"):
            OpenRouterClient("", "").diagnose({})

    @patch("app.ai.client.time.sleep")
    def test_retry(self, sleep):
        responses = iter([httpx.Response(429), httpx.Response(503),
                          httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(DIAGNOSIS)}}]})])
        transport = httpx.MockTransport(lambda request: next(responses))
        result = OpenRouterClient("key", "model", transport).diagnose({})
        self.assertEqual(result.root_cause, DIAGNOSIS["root_cause"])
        self.assertEqual(sleep.call_count, 2)

    def test_redaction_and_prompt_limits(self):
        self.assertNotIn("supersecret", redact("password=supersecret"))
        messages = build_messages({"logs": {"entries": [{"text": "x" * 10000}]}})
        self.assertLess(len(messages[1]["content"]), 3000)
        self.assertIn("untrusted", messages[0]["content"])

    def test_api_preserves_evidence_on_ai_failure(self):
        app.dependency_overrides[require_user] = lambda: {"id": "test", "token": "test"}
        try:
            with patch("app.api.investigation.run_investigation", return_value={
                "status": "partial", "diagnosis": None, "investigation": {"pods": {}}
            }):
                response = TestClient(app).post("/investigate")
            self.assertEqual(response.status_code, 200)
            self.assertIsNone(response.json()["diagnosis"])
            self.assertIn("pods", response.json()["investigation"])
        finally:
            app.dependency_overrides.clear()

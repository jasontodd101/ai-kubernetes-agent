import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.kubernetes.contexts import list_contexts, resolve_context


class ContextTests(unittest.TestCase):
    @patch("app.kubernetes.contexts.subprocess.run")
    def test_contexts_hide_credentials(self, run):
        config = {"current-context": "local", "contexts": [
            {"name": "local", "context": {"cluster": "kind-local", "user": "admin"}}],
            "clusters": [{"name": "kind-local"}, {"name": "unused"}],
            "users": [{"name": "admin", "user": {"token": "private"}}]}
        run.return_value = SimpleNamespace(returncode=0, stdout=json.dumps(config))
        rows = list_contexts()
        self.assertEqual(rows[0], {"context": "local", "cluster": "kind-local", "current": True})
        self.assertNotIn("private", json.dumps(rows))
        self.assertIsNone(rows[1]["context"])
        self.assertNotIn("--raw", run.call_args.args[0])

    @patch("app.kubernetes.contexts.list_contexts")
    def test_reject_unknown_context(self, contexts):
        contexts.return_value = [{"context": "local", "cluster": "kind-local", "current": True}]
        self.assertEqual(resolve_context("", None), "local")
        with self.assertRaises(ValueError):
            resolve_context("", "unknown")

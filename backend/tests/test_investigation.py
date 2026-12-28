import unittest
from unittest.mock import patch
import subprocess

from app.kubernetes.executor import KubectlError, KubectlExecutor
from app.kubernetes.inspectors import inspect_pods, inspect_deployments, inspect_network, analyze_events
from app.services.investigation import InvestigationService


class FakeExecutor:
    def get_json(self, resource, namespace=None):
        if resource == "events":
            raise KubectlError("Unable to read events")
        return {"items": []}

    def logs(self, *args):
        return "startup failed"


class InvestigationTests(unittest.TestCase):
    def test_pod_states(self):
        pod = {"metadata": {"name": "api", "namespace": "default"},
               "status": {"containerStatuses": [{"state": {"waiting": {"reason": "CrashLoopBackOff"}}}]}}
        result = inspect_pods([pod])
        self.assertFalse(result["healthy"])
        self.assertEqual(result["problematic_pods"][0]["status"], "CrashLoopBackOff")

    def test_runtime_init_oom(self):
        pod = {"status": {"containerStatuses": [{"state": {"waiting": {
            "reason": "RunContainerError", "message": "container init was OOM-killed"}}}]}}
        self.assertEqual(inspect_pods([pod])["problematic_pods"][0]["status"], "OOMKilled")

    def test_previous_oom(self):
        pod = {"status": {"containerStatuses": [{"state": {"waiting": {"reason": "CrashLoopBackOff"}},
                "lastState": {"terminated": {"reason": "OOMKilled"}}}]}}
        self.assertEqual(inspect_pods([pod])["problematic_pods"][0]["status"], "OOMKilled")

    def test_deployment_and_network(self):
        deployment = {"metadata": {"name": "api"}, "spec": {"replicas": 2}, "status": {"availableReplicas": 1}}
        self.assertEqual(len(inspect_deployments([deployment])["unhealthy"]), 1)
        service = {"metadata": {"name": "api"}, "spec": {"selector": {"app": "api"}}}
        issues = inspect_network([service], [], [])["findings"][0]["issues"]
        self.assertIn("Service selector matches no pods", issues)
        self.assertIn("No ready endpoints", issues)

    def test_warning_events(self):
        result = analyze_events([{"type": "Warning", "reason": "FailedScheduling"}, {"type": "Normal"}])
        self.assertEqual(len(result["findings"]), 1)

    def test_partial_result(self):
        result = InvestigationService(FakeExecutor()).investigate()
        self.assertEqual(result["status"], "partial")
        self.assertIsNone(result["investigation"]["events"])

    @patch("app.kubernetes.executor.subprocess.run", side_effect=subprocess.TimeoutExpired("kubectl", 20))
    def test_timeout(self, run):
        with self.assertRaises(KubectlError):
            KubectlExecutor().get_json("pods")
        self.assertNotIn("shell", run.call_args.kwargs)

    def test_reject_write(self):
        with self.assertRaises(ValueError):
            KubectlExecutor().run(["delete", "pods"])


if __name__ == "__main__":
    unittest.main()

"""Create and clean up isolated failure scenarios on a local kind cluster."""
import argparse
import json
import subprocess
import time
import uuid

from app.ai.client import OpenRouterClient, ReasoningError
from app.core.config import get_settings
from app.kubernetes.executor import KubectlExecutor
from app.services.investigation import InvestigationService


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", required=True)
    parser.add_argument("--scenario", choices=["crash", "image", "oom", "selector"], action="append")
    parser.add_argument("--ai", action="store_true", help="Send synthetic evidence to the configured free model")
    args = parser.parse_args()
    if not args.context.startswith("kind-"):
        parser.error("Use a local kind context beginning with kind-")
    settings = get_settings()
    if args.ai and settings.openrouter_model != "openrouter/free" and not settings.openrouter_model.endswith(":free"):
        parser.error("AI tests require a free OpenRouter model")
    base = ["kubectl", "--context", args.context, "--request-timeout=15s"]

    def kubectl(*command, data=None):
        return subprocess.run(base + list(command), input=json.dumps(data) if data else None,
                              capture_output=True, text=True, timeout=30, check=True)

    suffix = uuid.uuid4().hex[:8]
    created = []
    executor = KubectlExecutor(settings.kubeconfig_path, args.context)
    scenarios = args.scenario or ["crash", "image", "oom", "selector"]
    try:
        for scenario in scenarios:
            ns = f"ai-agent-test-{suffix}-{scenario}"
            kubectl("create", "namespace", ns)
            created.append(ns)
            container = {"name": "test", "image": "busybox:1.36"}
            if scenario == "crash":
                container["command"] = ["sh", "-c", 'echo "REQUIRED_CONFIG missing"; exit 1']
            elif scenario == "image":
                container["image"] = "registry.k8s.io/pause:invalid-ai-agent-test"
            elif scenario == "oom":
                container.update({"command": ["dd", "if=/dev/zero", "of=/memory/fill", "bs=1M", "count=512"],
                                  "resources": {"limits": {"memory": "256Mi"}}})
            else:
                container["command"] = ["sleep", "600"]
            pod = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": scenario, "namespace": ns,
                    "labels": {"app": "actual"}}, "spec": {"containers": [container]}}
            if scenario == "oom":
                pod["spec"]["volumes"] = [{"name": "memory", "emptyDir": {"medium": "Memory", "sizeLimit": "512Mi"}}]
                container["volumeMounts"] = [{"name": "memory", "mountPath": "/memory"}]
            kubectl("create", "-f", "-", data=pod)
            if scenario == "selector":
                service = {"apiVersion": "v1", "kind": "Service",
                           "metadata": {"name": "mismatch", "namespace": ns},
                           "spec": {"selector": {"app": "wrong"}, "ports": [{"port": 80}]}}
                kubectl("create", "-f", "-", data=service)

        for scenario, ns in zip(scenarios, created):
            deadline = time.monotonic() + 180
            while True:
                result = InvestigationService(executor).investigate(ns)
                evidence = result["investigation"]
                statuses = [p["status"] for p in evidence["pods"]["problematic_pods"]]
                network = evidence["network"] or {}
                mismatch = any("Service selector matches no pods" in f["issues"] for f in network.get("findings", []))
                found = ((scenario == "crash" and "CrashLoopBackOff" in statuses) or
                         (scenario == "image" and any(s in ("ImagePullBackOff", "ErrImagePull") for s in statuses)) or
                         (scenario == "oom" and "OOMKilled" in statuses) or
                         (scenario == "selector" and mismatch))
                if found or time.monotonic() >= deadline:
                    break
                time.sleep(5)
            print(f"{scenario}: {'PASS' if found else 'NOT OBSERVED'} (pod states: {statuses}, selector mismatch: {mismatch})", flush=True)
            if args.ai and found:
                try:
                    diagnosis = OpenRouterClient(settings.openrouter_api_key, settings.openrouter_model).diagnose(evidence)
                    print(f"  AI: {diagnosis.root_cause} (confidence {diagnosis.confidence}%)", flush=True)
                except ReasoningError as exc:
                    print(f"  AI unavailable: {exc}", flush=True)
    finally:
        for ns in created:
            try:
                kubectl("delete", "namespace", ns, "--wait=false")
                print(f"Requested cleanup: {ns}", flush=True)
            except (subprocess.SubprocessError, OSError):
                print(f"Cleanup failed for {ns}; remove it manually.", flush=True)


if __name__ == "__main__":
    main()

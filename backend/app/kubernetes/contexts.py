"""Read kubeconfig context names without returning credentials."""
from typing import Optional

import json
import subprocess

from app.kubernetes.executor import KubectlError


def list_contexts(kubeconfig: str = "") -> list[dict]:
    command = ["kubectl"]
    if kubeconfig:
        command += ["--kubeconfig", kubeconfig]
    command += ["config", "view", "-o", "json"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=10, check=False)
        if result.returncode:
            raise KubectlError("Unable to read kubeconfig. Check its path and permissions.")
        data = json.loads(result.stdout)
    except FileNotFoundError:
        raise KubectlError("kubectl is not installed or is not on PATH") from None
    except (subprocess.TimeoutExpired, OSError, ValueError):
        raise KubectlError("Unable to read kubeconfig. Check its path and permissions.") from None
    current = data.get("current-context", "")
    contexts = [{"context": item["name"], "cluster": item["context"].get("cluster", ""),
                 "current": item["name"] == current}
                for item in data.get("contexts", [])]
    referenced = {item["cluster"] for item in contexts}
    for cluster in data.get("clusters", []):
        if cluster["name"] not in referenced:
            contexts.append({"context": None, "cluster": cluster["name"], "current": False})
    return contexts


def resolve_context(kubeconfig: str, requested: Optional[str], default: str = "") -> str:
    contexts = list_contexts(kubeconfig)
    selected = requested or default or next((c["context"] for c in contexts if c["current"]), "")
    if not selected or not any(c["context"] == selected for c in contexts):
        raise ValueError("Select a valid kubeconfig context before investigating.")
    return selected

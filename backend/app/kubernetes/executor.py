from typing import Optional
"""Read-only kubectl execution."""
import json
import subprocess
from dataclasses import dataclass

from loguru import logger


class KubectlError(RuntimeError):
    pass


@dataclass
class CommandResult:
    stdout: str
    stderr: str
    returncode: int


class KubectlExecutor:
    def __init__(self, kubeconfig: str = "", context: str = "", timeout: int = 20):
        self.prefix = ["kubectl", "--request-timeout=15s"]
        if kubeconfig:
            self.prefix += ["--kubeconfig", kubeconfig]
        if context:
            self.prefix += ["--context", context]
        self.timeout = timeout

    def run(self, args: list[str]) -> CommandResult:
        # Arguments are constructed internally, never taken as commands from HTTP.
        if not args or args[0] not in {"get", "logs"}:
            raise ValueError("Only read-only get and logs commands are supported")
        logger.debug("Running kubectl {}", args[0])
        try:
            result = subprocess.run(self.prefix + args, capture_output=True, text=True,
                                    timeout=self.timeout, check=False)
        except FileNotFoundError as exc:
            raise KubectlError("kubectl is not installed or is not on PATH") from exc
        except subprocess.TimeoutExpired as exc:
            raise KubectlError("kubectl timed out") from exc
        except OSError as exc:
            raise KubectlError("Unable to start kubectl") from exc
        return CommandResult(result.stdout, result.stderr, result.returncode)

    def get_json(self, resource: str, namespace: Optional[str] = None) -> dict:
        scope = ["-n", namespace] if namespace else ["-A"]
        result = self.run(["get", resource, *scope, "-o", "json"])
        if result.returncode:
            error = result.stderr.lower()
            if "forbidden" in error or "unauthorized" in error:
                raise KubectlError("Cluster access denied. Check your Kubernetes credentials and RBAC permissions.")
            if "connection refused" in error or "unable to connect" in error or "i/o timeout" in error:
                raise KubectlError("Unable to connect to Kubernetes. Check the cluster, kubeconfig and network.")
            if "no configuration" in error or "no such file" in error or "current-context" in error:
                raise KubectlError("Kubeconfig or context is missing. Check KUBECONFIG_PATH and your local configuration.")
            raise KubectlError(f"Unable to read {resource}; check cluster access and RBAC")
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise KubectlError(f"Invalid kubectl JSON for {resource}") from exc

    def logs(self, pod: str, namespace: str, container: str, previous: bool) -> str:
        args = ["logs", pod, "-n", namespace, "-c", container, "--tail=80", "--limit-bytes=12000"]
        if previous:
            args.append("--previous")
        result = self.run(args)
        if result.returncode:
            raise KubectlError(f"Unable to read logs for {namespace}/{pod}/{container}")
        return result.stdout[-12000:]

from typing import Callable, Optional
from app.kubernetes.executor import KubectlExecutor, KubectlError
from app.kubernetes.inspectors import (
    analyze_events, collect_logs, inspect_deployments, inspect_network, inspect_pods,
)


class InvestigationService:
    def __init__(self, executor: KubectlExecutor):
        self.executor = executor

    def investigate(self, namespace: Optional[str] = None,
                    progress: Callable[[str], None] = lambda _: None) -> dict:
        # Pod access is required to begin. Other failures are reported per section.
        progress("pods")
        pods = self.executor.get_json("pods", namespace).get("items", [])
        evidence = {"pods": inspect_pods(pods)}
        progress("logs")
        evidence["logs"] = collect_logs(self.executor, pods)
        errors = []
        for section, resource, inspect in [
            ("events", "events", analyze_events),
            ("deployments", "deployments", inspect_deployments),
        ]:
            progress(section)
            try:
                items = self.executor.get_json(resource, namespace).get("items", [])
                evidence[section] = inspect(items)
            except KubectlError as exc:
                evidence[section] = None
                errors.append({"section": section, "message": str(exc)})
        progress("network")
        try:
            services = self.executor.get_json("services", namespace).get("items", [])
            endpoints = self.executor.get_json("endpoints", namespace).get("items", [])
            evidence["network"] = inspect_network(services, endpoints, pods)
        except KubectlError as exc:
            evidence["network"] = None
            errors.append({"section": "network", "message": str(exc)})
        partial = bool(errors or evidence["logs"]["errors"] or evidence["logs"]["limit_reached"])
        no_issues = (not partial and evidence["pods"]["healthy"] and
                     not evidence["deployments"]["unhealthy"] and
                     not evidence["network"]["findings"] and not evidence["events"]["findings"])
        return {"status": "partial" if partial else "success", "investigation": evidence,
                "errors": errors, "no_issues_detected": no_issues}

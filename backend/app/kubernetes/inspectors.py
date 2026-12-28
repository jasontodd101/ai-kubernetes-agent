from typing import Optional
"""Summarize Kubernetes API objects returned by kubectl."""
from datetime import datetime, timezone

from app.kubernetes.executor import KubectlExecutor, KubectlError

WAITING_ERRORS = {"CrashLoopBackOff", "ImagePullBackOff", "ErrImagePull", "Error", "CreateContainerConfigError", "CreateContainerError"}
WARNING_REASONS = {"FailedScheduling", "BackOff", "FailedMount", "FailedPull", "ErrImagePull", "Unhealthy", "Failed", "FailedCreate"}


def metadata(item: dict) -> tuple[str, str]:
    meta = item.get("metadata", {})
    return meta.get("name", ""), meta.get("namespace", "default")


def container_statuses(pod: dict) -> list[dict]:
    status = pod.get("status", {})
    return status.get("initContainerStatuses", []) + status.get("containerStatuses", [])


def pod_problem(pod: dict) -> Optional[str]:
    status = pod.get("status", {})
    for container in container_statuses(pod):
        state = container.get("state", {})
        reason = state.get("waiting", {}).get("reason")
        terminated = state.get("terminated", {})
        last_terminated = container.get("lastState", {}).get("terminated", {})
        waiting_message = state.get("waiting", {}).get("message", "").lower()
        if reason == "RunContainerError" and ("oom-killed" in waiting_message or "oomkilled" in waiting_message):
            return "OOMKilled"
        if reason and last_terminated.get("reason") == "OOMKilled":
            return "OOMKilled"
        if reason in WAITING_ERRORS:
            return reason
        if terminated.get("reason") == "OOMKilled":
            return "OOMKilled"
        if terminated and terminated.get("exitCode", 0) != 0:
            return terminated.get("reason", "Error")
        if reason == "ContainerCreating":
            timestamp = pod.get("metadata", {}).get("creationTimestamp")
            if timestamp:
                try:
                    created = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                    if (datetime.now(timezone.utc) - created).total_seconds() > 300:
                        return "ContainerCreating"
                except ValueError:
                    pass
    phase = status.get("phase")
    if phase in {"Pending", "Failed", "Unknown"}:
        return "Error" if phase == "Failed" else phase
    return None


def inspect_pods(items: list[dict]) -> dict:
    problems = []
    for pod in items:
        reason = pod_problem(pod)
        if reason:
            name, namespace = metadata(pod)
            problems.append({"name": name, "namespace": namespace, "status": reason})
    return {"healthy": not problems, "problematic_pods": problems, "total": len(items)}


def collect_logs(executor: KubectlExecutor, pods: list[dict]) -> dict:
    logs, errors = [], []
    for pod in pods:
        if not pod_problem(pod):
            continue
        name, namespace = metadata(pod)
        for container in container_statuses(pod):
            if len(logs) + len(errors) >= 20:
                return {"entries": logs, "errors": errors, "limit_reached": True}
            state = container.get("state", {})
            previous = container.get("restartCount", 0) > 0
            if state.get("waiting") and not previous:
                continue
            try:
                output = executor.logs(name, namespace, container["name"], previous)
                logs.append({"pod": name, "namespace": namespace, "container": container["name"],
                             "previous": previous, "text": output})
            except KubectlError as exc:
                errors.append(str(exc))
    return {"entries": logs, "errors": errors, "limit_reached": False}


def analyze_events(items: list[dict]) -> dict:
    findings = []
    for event in items:
        reason = event.get("reason", "")
        if event.get("type") == "Warning" or reason in WARNING_REASONS:
            involved = event.get("involvedObject", {})
            findings.append({"namespace": event.get("metadata", {}).get("namespace", "default"),
                             "reason": reason, "message": event.get("message", "")[:1000],
                             "resource": involved.get("name", ""), "count": event.get("count", 1),
                             "last_seen": event.get("lastTimestamp") or event.get("eventTime")})
    findings.sort(key=lambda x: x["last_seen"] or "", reverse=True)
    return {"findings": findings[:100], "truncated": len(findings) > 100}


def inspect_deployments(items: list[dict]) -> dict:
    findings = []
    for item in items:
        name, namespace = metadata(item)
        spec, status = item.get("spec", {}), item.get("status", {})
        desired = spec.get("replicas", 1)
        available = status.get("availableReplicas", 0)
        conditions = status.get("conditions", [])
        failed = any((c.get("type") == "ReplicaFailure" and c.get("status") == "True")
                     or c.get("reason") == "ProgressDeadlineExceeded" for c in conditions)
        stale = status.get("observedGeneration", 0) < item.get("metadata", {}).get("generation", 0)
        if available < desired or failed or stale:
            findings.append({"name": name, "namespace": namespace, "desired": desired,
                             "available": available, "unavailable": status.get("unavailableReplicas", max(0, desired - available)),
                             "conditions": conditions, "generation_pending": stale})
    return {"unhealthy": findings, "total": len(items)}


def inspect_network(services: list[dict], endpoints: list[dict], pods: list[dict]) -> dict:
    endpoint_map = {metadata(item): item for item in endpoints}
    findings = []
    for service in services:
        name, namespace = metadata(service)
        spec = service.get("spec", {})
        if spec.get("type") == "ExternalName":
            continue
        selector = spec.get("selector") or {}
        matching = [p for p in pods if metadata(p)[1] == namespace and
                    all(p.get("metadata", {}).get("labels", {}).get(k) == v for k, v in selector.items())] if selector else []
        subsets = endpoint_map.get((name, namespace), {}).get("subsets", [])
        ready = sum(len(s.get("addresses", [])) for s in subsets)
        issues = []
        if selector and not matching:
            issues.append("Service selector matches no pods")
        if not ready:
            issues.append("No ready endpoints")
        if issues:
            findings.append({"name": name, "namespace": namespace, "issues": issues,
                             "matching_pods": len(matching), "ready_endpoints": ready})
    return {"findings": findings, "total_services": len(services),
            "dns_note": "Endpoint and selector checks only; DNS resolution is not actively tested."}

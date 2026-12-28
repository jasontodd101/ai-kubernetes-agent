from collections.abc import Callable
from typing import Optional

from app.ai.agent import KubernetesAgent
from app.ai.client import OpenRouterClient, ReasoningError
from app.core.config import Settings
from app.kubernetes.executor import KubectlExecutor
from app.services.investigation import InvestigationService
from app.services.supabase import HistoryError, HistoryStore


def run_investigation(settings: Settings, user: dict, namespace: Optional[str] = None,
                      progress: Callable[[str], None] = lambda _: None, context: Optional[str] = None) -> dict:
    executor = KubectlExecutor(settings.kubeconfig_path, context or settings.kube_context)
    result = InvestigationService(executor).investigate(namespace, progress=progress)
    progress("ai")
    agent = KubernetesAgent(OpenRouterClient(settings.openrouter_api_key, settings.openrouter_model))
    try:
        result["diagnosis"] = agent.analyze(result["investigation"]).model_dump()
        result["diagnosis_error"] = None
    except ReasoningError as exc:
        result["diagnosis"] = None
        result["diagnosis_error"] = str(exc)
        result["status"] = "partial"
    progress("history")
    try:
        HistoryStore(settings, user).save(namespace, result)
        result["history_error"] = None
    except HistoryError as exc:
        result["history_error"] = str(exc)
        result["status"] = "partial"
    return result

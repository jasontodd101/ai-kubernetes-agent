from app.ai.client import OpenRouterClient
from app.ai.models import Diagnosis


class KubernetesAgent:
    """Turn collected evidence into a diagnosis for human review."""
    def __init__(self, client: OpenRouterClient):
        self.client = client

    def analyze(self, evidence: dict) -> Diagnosis:
        return self.client.diagnose(evidence)

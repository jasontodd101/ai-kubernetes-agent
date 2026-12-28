"""OpenRouter chat completions client."""
import re
import time

import httpx
from loguru import logger
from pydantic import ValidationError

from app.ai.models import Diagnosis
from app.ai.prompt import build_messages


class ReasoningError(RuntimeError):
    pass


class OpenRouterClient:
    def __init__(self, api_key: str, model: str, transport=None):
        self.api_key = api_key
        self.model = model
        self.transport = transport

    def diagnose(self, evidence: dict) -> Diagnosis:
        if not self.api_key or not self.model:
            raise ReasoningError("Configure OPENROUTER_API_KEY and OPENROUTER_MODEL to enable diagnosis")
        payload = {
            "model": self.model,
            "messages": build_messages(evidence),
            "temperature": 0,
            "max_tokens": 4096,
            "provider": {"require_parameters": True},
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "kubernetes_diagnosis", "strict": True,
                                "schema": Diagnosis.model_json_schema()},
            },
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        repaired = False
        with httpx.Client(timeout=90.0, transport=self.transport) as client:
            for attempt in range(4):
                try:
                    response = client.post("https://openrouter.ai/api/v1/chat/completions",
                                           headers=headers, json=payload)
                except httpx.RequestError:
                    logger.warning("OpenRouter connection failed (attempt {})", attempt + 1)
                    if attempt == 3:
                        raise ReasoningError("Unable to reach OpenRouter") from None
                    time.sleep(2 ** attempt)
                    continue
                if response.status_code in {429, 502, 503, 504} and attempt < 3:
                    logger.warning("OpenRouter returned HTTP {} (attempt {})", response.status_code, attempt + 1)
                    time.sleep(2 ** attempt)
                    continue
                if not response.is_success:
                    logger.warning("OpenRouter returned HTTP {}", response.status_code)
                    raise ReasoningError(f"OpenRouter request failed (HTTP {response.status_code})")
                try:
                    content = response.json()["choices"][0]["message"]["content"]
                    if not isinstance(content, str):
                        raise ValueError("Missing text content")
                    content = re.sub(r"^\s*\`\`\`(?:json)?\s*|\s*\`\`\`\s*$", "", content.strip(), flags=re.I)
                    return Diagnosis.model_validate_json(content)
                except (ValueError, KeyError, IndexError, TypeError, ValidationError):
                    if not repaired:
                        repaired = True
                        payload["messages"].append({"role": "user", "content":
                            "Return only a complete JSON object matching the supplied schema. Include every required field."})
                        continue
                    raise ReasoningError("OpenRouter returned an invalid diagnosis after retrying") from None
        raise ReasoningError("OpenRouter request failed")

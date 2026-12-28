from pydantic import BaseModel, ConfigDict, Field


class Diagnosis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    root_cause: str
    explanation: str
    fix: str
    kubectl_commands: list[str]
    prevention: str
    confidence: int = Field(ge=0, le=100)
    confidence_reason: str

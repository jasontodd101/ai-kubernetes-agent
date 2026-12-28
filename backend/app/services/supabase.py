"""Verify Supabase users and access history using their own JWT and RLS."""
from typing import Optional

import httpx
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings

bearer = HTTPBearer(auto_error=False)


def supabase_headers(settings: Settings, token: str) -> dict[str, str]:
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise HTTPException(503, "Supabase is not configured")
    return {"apikey": settings.supabase_anon_key, "Authorization": f"Bearer {token}"}


def require_user(credentials: HTTPAuthorizationCredentials = Depends(bearer),
                 settings: Settings = Depends(get_settings)) -> dict:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(401, "Sign in required")
    headers = supabase_headers(settings, credentials.credentials)
    try:
        response = httpx.get(settings.supabase_url.rstrip("/") + "/auth/v1/user",
                             headers=headers, timeout=10)
    except httpx.RequestError:
        raise HTTPException(503, "Authentication service unavailable") from None
    if response.status_code != 200:
        raise HTTPException(401 if response.status_code in (401, 403) else 503, "Session could not be verified")
    try:
        user_id = response.json()["id"]
    except (ValueError, KeyError, TypeError):
        raise HTTPException(503, "Invalid authentication response") from None
    return {"id": user_id, "token": credentials.credentials}


class HistoryError(RuntimeError):
    pass


class HistoryStore:
    def __init__(self, settings: Settings, user: dict):
        self.url = settings.supabase_url.rstrip("/") + "/rest/v1/investigations"
        self.headers = supabase_headers(settings, user["token"])
        self.user_id = user["id"]

    def save(self, namespace: Optional[str], result: dict) -> None:
        diagnosis = result.get("diagnosis") or {}
        row = {"user_id": self.user_id, "namespace": namespace or "all",
               "root_cause": diagnosis.get("root_cause"), "confidence": diagnosis.get("confidence"),
               "status": result["status"], "diagnosis": diagnosis or None}
        try:
            response = httpx.post(self.url, headers={**self.headers, "Prefer": "return=minimal"},
                                  json=row, timeout=10)
            response.raise_for_status()
        except httpx.HTTPError:
            raise HistoryError("Unable to save investigation history") from None

    def list_recent(self) -> list[dict]:
        try:
            response = httpx.get(self.url, headers=self.headers, timeout=10,
                                 params={"user_id": f"eq.{self.user_id}", "order": "created_at.desc", "limit": "50"})
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError):
            raise HistoryError("Unable to load investigation history") from None

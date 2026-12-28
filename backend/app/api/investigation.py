import json
import queue
import threading
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.kubernetes.executor import KubectlError
from app.kubernetes.contexts import list_contexts, resolve_context
from app.services.runner import run_investigation
from app.services.supabase import HistoryError, HistoryStore, require_user

router = APIRouter()


class InvestigationRequest(BaseModel):
    context: Optional[str] = Field(default=None, max_length=253)
    namespace: Optional[str] = Field(default=None, max_length=63, pattern=r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")


def selected_context(settings: Settings, request: Optional[InvestigationRequest]) -> Optional[str]:
    if not request or not request.context:
        return None
    try:
        return resolve_context(settings.kubeconfig_path, request.context)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except KubectlError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/clusters")
def clusters(user: dict = Depends(require_user), settings: Settings = Depends(get_settings)) -> list[dict]:
    try:
        return list_contexts(settings.kubeconfig_path)
    except KubectlError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/investigate")
def investigate(request: Optional[InvestigationRequest] = None, user: dict = Depends(require_user),
                settings: Settings = Depends(get_settings)) -> dict:
    try:
        return run_investigation(settings, user, request.namespace if request else None,
                                 context=selected_context(settings, request))
    except KubectlError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/investigate/stream")
def stream_investigation(request: Optional[InvestigationRequest] = None, user: dict = Depends(require_user),
                         settings: Settings = Depends(get_settings)) -> StreamingResponse:
    namespace = request.namespace if request else None
    context = selected_context(settings, request)

    def events():
        messages = queue.Queue()

        def send(kind: str, data: dict):
            messages.put((kind, data))

        def work():
            try:
                result = run_investigation(settings, user, namespace,
                                           progress=lambda step: send("progress", {"step": step}), context=context)
                send("result", result)
            except KubectlError as exc:
                send("error", {"message": str(exc)})
            except Exception:
                send("error", {"message": "Investigation failed"})
            finally:
                messages.put(None)

        threading.Thread(target=work, daemon=True).start()
        while True:
            try:
                item = messages.get(timeout=10)
            except queue.Empty:
                yield ": keepalive\n\n"
                continue
            if item is None:
                break
            kind, data = item
            yield f"event: {kind}\ndata: {json.dumps(data)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/history")
def history(user: dict = Depends(require_user), settings: Settings = Depends(get_settings)) -> list[dict]:
    try:
        return HistoryStore(settings, user).list_recent()
    except HistoryError as exc:
        raise HTTPException(503, str(exc)) from exc

"""Emit one JSON record when the ASGI request finishes, including streamed bodies."""
import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from time import perf_counter
from uuid import uuid4

from app.core.config import settings
from app.core.logger import LOG_DIR

audit = logging.getLogger("chat.audit")
audit.setLevel(logging.INFO)
audit.propagate = False
if not audit.handlers:
    audit.addHandler(RotatingFileHandler(f"{LOG_DIR}/audit.jsonl", maxBytes=10_000_000,
                                         backupCount=5, encoding="utf-8"))


def actor_id(username):
    return hmac.new(settings.SECRET_KEY.encode(), b"audit:" + username.encode(),
                    hashlib.sha256).hexdigest()[:32]


class AuditMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        started = perf_counter()
        request_id = uuid4().hex
        state = scope.setdefault("state", {})
        status, finished = 500, False

        async def observe(message):
            nonlocal status, finished
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", []).append((b"x-request-id", request_id.encode()))
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                finished = True

        try:
            await self.app(scope, receive, observe)
        finally:
            outcome = "ok" if finished else "disconnected"
            if status >= 400:
                outcome = {429: "rate_limited", 503: "unavailable"}.get(status, "error")
            record = {
                "timestamp": datetime.now(timezone.utc).isoformat(), "request_id": request_id,
                "method": scope["method"], "endpoint": getattr(scope.get("route"), "path", "unknown"),
                "user_id": state.get("actor"), "role": state.get("role"),
                "chunk_ids": state.get("chunk_ids", []), "status": status,
                "outcome": state.get("outcome", outcome),
                "latency_ms": round((perf_counter() - started) * 1000, 3),
            }
            audit.info(json.dumps(record, separators=(",", ":")))

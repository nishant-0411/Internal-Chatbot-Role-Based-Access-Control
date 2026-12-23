"""Exercise the production ASGI route with 100 requests and an isolated Redis."""
import asyncio
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
from time import perf_counter
from unittest.mock import patch

import httpx

from benchmarks.r1 import configure
from benchmarks.redis_fixture import isolated_redis

HERE = Path(__file__).resolve().parent


async def burst(app, token):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://test") as client:
        headers = {"Authorization": "Bearer " + token, "Accept": "text/event-stream"}
        start = perf_counter()
        responses = await asyncio.gather(*[
            client.post("/chat", headers=headers, json={
                "conversation_id": str(i), "query": "When are fire drills conducted?"
            }) for i in range(100)])
        elapsed = perf_counter() - start
    return responses, elapsed


def main():
    configure()
    os.environ.update(DATA_PATH=str(HERE.parent / "data"), CHAT_LIMIT="10",
                      CHAT_WINDOW_SECONDS="60")
    from app.core import cache
    from app.core.security import create_access_tokens
    from app.services import rag_orchestrator
    from app.services.index_builder import build_index
    from app.services.retrieval import initialize_bm25
    from main import app

    async def stub(prompt):
        yield "Synthetic answer"

    build_index()
    initialize_bm25()
    subject = "burst@example.invalid"
    token = create_access_tokens({"role": "hr", "sub": subject})
    with isolated_redis(os.environ["R1_REDIS_SERVER"]) as db, patch.object(
        cache, "redis_client", db
    ), patch.object(rag_orchestrator, "stream_ollama", stub):
        responses, elapsed = asyncio.run(burst(app, token))
        counts = Counter(r.status_code for r in responses)
        members = db.zcard("limit:chat:" + cache.digest(subject))
        report = {
            "utc": datetime.now(timezone.utc).isoformat(), "platform": platform.platform(),
            "python": platform.python_version(), "redis": db.info("server")["redis_version"],
            "fastapi": version("fastapi"), "transport": "in-process ASGI, stubbed Ollama",
            "requests": len(responses), "limit": 10, "window_s": 60,
            "elapsed_s": elapsed, "statuses": counts, "window_members": members,
            "unique_request_ids": len({r.headers["x-request-id"] for r in responses}),
            "retry_after_seconds": sorted({int(r.headers["retry-after"]) for r in responses
                                           if r.status_code == 429}),
            "completed_streams": sum("event: done" in r.text for r in responses),
        }
        print(json.dumps(report, indent=2))
        if (counts != {200: 10, 429: 90} or members != 10 or elapsed >= 1 or
                report["unique_request_ids"] != 100 or report["completed_streams"] != 10
                or report["retry_after_seconds"] != [60]):
            raise RuntimeError("Burst did not meet the quota test criteria")
        (HERE / "r8_r9_burst.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()

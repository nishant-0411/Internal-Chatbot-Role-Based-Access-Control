import asyncio
import json
from unittest.mock import Mock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from benchmarks.r1 import configure
from benchmarks.r6_r7 import summarize

configure()
from app.api import chat
from app.services import rag_orchestrator as rag
from app.services import streaming


@pytest.fixture
def api(monkeypatch):
    app = FastAPI()
    app.include_router(chat.router)
    app.dependency_overrides[chat.get_current_user] = lambda: {"sub": "test", "role": "hr"}
    monkeypatch.setattr(chat, "enforce_chat_limit", Mock())
    monkeypatch.setattr(chat, "get_messages", lambda *args: [])
    monkeypatch.setattr(chat, "add_turn", Mock())
    monkeypatch.setattr(rag, "get_cached_query", Mock(return_value=None))
    monkeypatch.setattr(rag, "set_cached_query", Mock())
    monkeypatch.setattr(rag, "retrieve", Mock(return_value=[]))
    with TestClient(app) as client:
        yield client


def ollama(monkeypatch, body, status=200):
    def handler(request):
        assert json.loads(request.content)["stream"] is True
        return httpx.Response(status, content=body)
    client = httpx.AsyncClient
    monkeypatch.setattr(streaming.httpx, "AsyncClient", lambda **kwargs: client(
        transport=httpx.MockTransport(handler), **kwargs))


def post(api):
    return api.post("/chat", headers={"Accept": "text/event-stream"},
                    json={"conversation_id": "one", "query": "question"})


def test_sse_wire_format(api, monkeypatch):
    ollama(monkeypatch, '{"response":"₹5"}\n\n{"response":"\\nnext"}\n{"done":true}\n')
    response = post(api)
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-accel-buffering"] == "no"
    assert response.text == ('event: token\ndata: {"text": "₹5"}\n\n'
                             'event: token\ndata: {"text": "\\nnext"}\n\n'
                             'event: done\ndata: {}\n\n')
    chat.add_turn.assert_called_once_with("test", "one", "hr", "question", "₹5\nnext")
    assert rag.set_cached_query.call_args.args[-1] == "₹5\nnext"


@pytest.mark.parametrize("body,status", [
    ('{"response":"part"}\n', 200), ('{"response":"  ","done":true}', 200),
    ('{"error":"private details"}', 200), ('invalid', 200), ('unavailable', 503),
])
def test_failed_stream_is_not_saved(api, monkeypatch, body, status):
    ollama(monkeypatch, body, status)
    response = post(api)
    assert "event: error" in response.text
    assert "event: done" not in response.text
    assert "private details" not in response.text
    chat.add_turn.assert_not_called()
    rag.set_cached_query.assert_not_called()


def test_cached_stream(api):
    rag.get_cached_query.return_value = "cached"
    response = post(api)
    assert 'event: token\ndata: {"text": "cached"}' in response.text
    assert "event: done" in response.text
    rag.retrieve.assert_called_once()


def test_abort_after_first_token_releases_upstream(api, monkeypatch):
    closed = []
    async def waiting(prompt):
        try:
            yield "one"
            await asyncio.sleep(20)
        finally:
            closed.append(True)

    async def run():
        stream = rag.stream_response("example", "hr", username="test")
        assert await asyncio.wait_for(anext(stream), 2) == "one"
        await stream.aclose()

    monkeypatch.setattr(rag, "stream_ollama", waiting)
    asyncio.run(run())
    assert closed
    rag.set_cached_query.assert_not_called()


def test_load_criteria():
    a = {"start_s": 0, "end_s": 3, "ttft_s": 1}
    b = {"start_s": .1, "end_s": 4, "ttft_s": 2}
    assert summarize([[a, b]])["p95_ttft_s"] == pytest.approx(1.95)
    assert summarize([[a, b]])["qualifies"]
    assert not summarize([[a, dict(b, error="broken")]])["qualifies"]
    assert not summarize([[a, dict(b, start_s=3.1)]])["qualifies"]
    assert not summarize([[a, dict(b, ttft_s=12)]])["qualifies"]


def test_recorded_load_results():
    from benchmarks.r6_r7 import HERE, TARGET

    report = json.loads((HERE / "r6_r7_results.json").read_text())
    assert report["target_seconds"] == TARGET
    samples = [s for level in report["samples"] for burst in level for s in burst]
    assert len(set(s["id"] for s in samples)) == len(samples)
    if "redis_answer_keys" in report:
        # Each unique user should have produced an independent cached first turn.
        assert report["redis_answer_keys"] == report["redis_histories"]
    else:
        assert report["redis_hits"] == 0  # Original pre-limiter benchmark.
    for sample in samples:
        if "error" not in sample:
            assert sample["events"] > 0
            assert 0 < sample["ttft_s"] <= sample["end_s"] - sample["start_s"]
    levels = [summarize(bursts) for bursts in report["samples"]]
    assert levels == report["levels"]
    assert {5, 10, 20}.issubset(level["sessions"] for level in levels)
    qualifying = [level for level in levels if level["qualifies"]]
    assert report["selected"] == max(qualifying, key=lambda level: level["sessions"], default=None)

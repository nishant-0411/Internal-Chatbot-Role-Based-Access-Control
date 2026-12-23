import asyncio
import json
from unittest.mock import Mock

import pytest
import redis
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
from app import seed
from app.api import auth
from app.core import audit, cache
from app.core.config import settings
from app.core.rate_limit import enforce_chat_limit
from app.core.security import create_access_tokens
from app.models import Employee
from app.services import rag_orchestrator as rag
from app.services.streaming import GenerationError
from benchmarks.r8_r9 import burst


def headers(user="alice@example.invalid", role="hr"):
    token = create_access_tokens({"sub": user, "role": role})
    return {"Authorization": "Bearer " + token, "Accept": "text/event-stream"}


def ask(client, user="alice@example.invalid", role="hr"):
    return client.post("/chat", headers=headers(user, role),
                       json={"query": "private query", "conversation_id": "private session"})


@pytest.fixture
def records(monkeypatch):
    result = []
    monkeypatch.setattr(audit.audit, "info", lambda line: result.append(json.loads(line)))
    return result


async def answer(prompt):
    yield "private answer"


def test_burst_and_user_isolation(live_redis, monkeypatch, records):
    monkeypatch.setattr(settings, "CHAT_LIMIT", 10)
    monkeypatch.setattr(settings, "CHAT_WINDOW_SECONDS", 60)
    monkeypatch.setattr(rag, "stream_ollama", answer)
    monkeypatch.setattr(rag, "retrieve", Mock(return_value=[]))
    token = headers()["Authorization"].split()[1]
    responses, _ = asyncio.run(burst(main.app, token))
    assert sum(r.status_code == 200 for r in responses) == 10
    assert sum(r.status_code == 429 for r in responses) == 90
    assert rag.retrieve.call_count == 10
    assert len(records) == len({r["request_id"] for r in records}) == 100
    assert sum(r["outcome"] == "rate_limited" for r in records) == 90
    with TestClient(main.app, raise_server_exceptions=True) as client:
        rejected = ask(client, role="finance")
        assert rejected.status_code == 429
        assert 1 <= int(rejected.headers["retry-after"]) <= 60
        assert ask(client, user="bob@example.invalid").status_code == 200


def test_sliding_window_removes_only_expired_requests(live_redis, monkeypatch):
    monkeypatch.setattr(settings, "CHAT_LIMIT", 2)
    monkeypatch.setattr(settings, "CHAT_WINDOW_SECONDS", 60)
    key = "limit:chat:" + cache.digest("alice")
    sec, usec = live_redis.time()
    now = sec * 1_000_000 + usec
    live_redis.zadd(key, {"expired": now - 61_000_000, "recent": now - 30_000_000})
    enforce_chat_limit("alice")
    assert live_redis.zcard(key) == 2
    assert live_redis.zscore(key, "expired") is None
    assert live_redis.zscore(key, "recent") is not None
    assert 0 < live_redis.ttl(key) <= 60
    with pytest.raises(HTTPException) as denied:
        enforce_chat_limit("alice")
    assert denied.value.status_code == 429
    assert 1 <= int(denied.value.headers["Retry-After"]) <= 30
    assert live_redis.zcard(key) == 2


def test_quota_outage_fails_before_generation(monkeypatch, records):
    db = Mock()
    db.eval.side_effect = redis.ConnectionError()
    monkeypatch.setattr(cache, "redis_client", db)
    response = ask(TestClient(main.app))
    assert response.status_code == 503
    assert records[0]["outcome"] == "unavailable"
    db.lrange.assert_not_called()


@pytest.mark.parametrize("failed", [True, False])
def test_audit_is_redacted_and_tracks_stream_outcome(monkeypatch, records, failed):
    async def generate(prompt):
        yield "private answer"
        if failed:
            raise GenerationError("private exception")

    db = Mock()
    db.eval.return_value = 0
    db.lrange.return_value = []
    db.get.return_value = None
    monkeypatch.setattr(cache, "redis_client", db)
    monkeypatch.setattr(main.chat, "add_turn", Mock())
    monkeypatch.setattr(rag, "stream_ollama", generate)
    monkeypatch.setattr(rag, "retrieve", Mock(return_value=[
        {"chunk_id": "general/doc.md#2:0", "score": 1, "content": "private text"}]))
    response = ask(TestClient(main.app))
    record, = records
    assert record["request_id"] == response.headers["x-request-id"]
    assert record["status"] == 200
    assert record["outcome"] == ("generation_error" if failed else "ok")
    assert record["user_id"] == audit.actor_id("alice@example.invalid")
    assert record["role"] == "hr"
    assert record["endpoint"] == "/chat"
    assert record["chunk_ids"] == ["general/doc.md#2:0"]
    assert record["latency_ms"] >= 0
    assert all(term not in json.dumps(record) for term in ("private", "alice", "Bearer", "eyJ"))


def test_auth_failure_and_missing_subject(records):
    client = TestClient(main.app)
    assert client.post("/chat", json={}).status_code == 401
    assert ask(client, user=" ").status_code == 401
    assert [r["status"] for r in records] == [401, 401]
    assert all(r["user_id"] is None for r in records)


@pytest.fixture
def database(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(auth, "SessionLocal", factory)
    monkeypatch.setattr(seed, "engine", engine)
    monkeypatch.setattr(seed, "SessionLocal", factory)
    yield factory
    engine.dispose()


def test_register_login_and_validation(database, records):
    fields = dict(employee_id="test", full_name="Tester", email="test@example.invalid",
                  department="HR", manager_id="M", password="synthetic password")
    credentials = dict(username=fields["email"], password=fields["password"])
    with TestClient(main.app) as client:
        assert client.get("/").status_code == 200
        assert client.post("/login", data=credentials).status_code == 401
        assert client.post("/register", json=fields).status_code == 201
        assert client.post("/register", json=fields).status_code == 400
        assert client.post("/login", data=dict(credentials, password="wrong")).status_code == 401
        token = client.post("/login", data=credentials).json()["access_token"]
        user = client.get("/jwt_validation", headers={"Authorization": "Bearer "+token})
        assert user.json()["user"]["role"] == "employee"
    assert all(value not in json.dumps(records) for value in (fields["email"], fields["password"], token))


def test_seed_uses_only_disposable_database(database, monkeypatch):
    row = dict(employee_id="T", full_name="Test", email="test@example.invalid",
               department="Compliance", manager_id="M", salary=100, leave_balance=5,
               leaves_taken=0, attendance_pct=99, performance_rating=4)
    monkeypatch.setattr(seed.pd, "read_csv", lambda path: seed.pd.DataFrame([row, row]))
    assert seed.seed() == (1, 1)
    with database() as session:
        assert session.query(Employee).one().role == "legal"
    monkeypatch.setattr(settings, "DEFAULT_PASSWORD", "")
    with pytest.raises(ValueError):
        seed.seed()

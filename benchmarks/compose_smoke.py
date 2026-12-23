"""Run with docker compose exec -T api python - < benchmarks/compose_smoke.py."""
import json
import secrets
from pathlib import Path

import httpx

from app.core.cache import redis_client
from app.core.config import settings


def main():
    assert redis_client.ping()
    identity = "smoke-" + secrets.token_hex(8)
    email = identity + "@example.invalid"
    password = secrets.token_urlsafe(24)
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=150) as client:
        client.post("/register", json={
            "employee_id": identity, "full_name": "Deployment Check", "email": email,
            "department": "General", "manager_id": "none", "password": password,
        }).raise_for_status()
        login = client.post("/login", data={"username": email, "password": password})
        token = login.raise_for_status().json()["access_token"]
        client.headers.update({"Authorization": "Bearer " + token})
        user = client.get("/jwt_validation").raise_for_status().json()["user"]
        assert user["role"] == "employee"
        print("Registration, login and JWT verification passed")
        result = client.post("/chat", headers={"Accept": "text/event-stream"}, json={
            "conversation_id": identity, "query": "How often are fire drills conducted? Answer in one sentence."
        }).raise_for_status()
        assert result.headers["content-type"].startswith("text/event-stream")
        assert result.text.endswith("event: done\ndata: {}\n\n")
        assert "event: error" not in result.text
        tokens = [json.loads(frame.split("data: ", 1)[1])["text"]
                  for frame in result.text.split("\n\n") if frame.startswith("event: token\n")]
        assert "".join(tokens).strip()
        print(f"{settings.OLLAMA_MODEL} returned {len(tokens)} token events and a done event")
        request_id = result.headers["x-request-id"]

    records = [json.loads(line) for line in Path("logs/audit.jsonl").read_text().splitlines()]
    record, = [row for row in records if row["request_id"] == request_id]
    assert record["outcome"] == "ok" and record["role"] == "employee"
    assert record["chunk_ids"] and all(k.startswith("general/") for k in record["chunk_ids"])
    assert any(redis_client.llen(key) == 2 for key in redis_client.scan_iter("chat:v3:*"))
    assert any(redis_client.get(key) == "".join(tokens) for key in redis_client.scan_iter("answer:v2:*"))
    print("Verified authorized handbook retrieval, audit record, Redis history and response cache")


if __name__ == "__main__":
    main()

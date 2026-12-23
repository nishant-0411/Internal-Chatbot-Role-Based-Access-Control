"""Run python -m benchmarks.r6_r7 with isolated Ollama already listening."""
import json
import os
import platform
import secrets
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import numpy as np
import redis
from jose import jwt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MODEL = "phi3:mini"
OLLAMA = "http://127.0.0.1:11476"
HOST = "http://127.0.0.1:18767"
TARGET = 10.0
QUESTIONS = [
    "How often are fire drills conducted?",
    "When is monthly salary credited to bank accounts?",
    "How many days of sick leave are allowed each year?",
    "How much is the employee referral reward?",
    "What is the typical resignation notice period?",
]
LEVELS = [(5, 6), (10, 3), (20, 2)]


def summarize(bursts):
    samples = [s for batch in bursts for s in batch]
    valid = [s for s in samples if "error" not in s]
    ttft = [s["ttft_s"] for s in valid]
    size = len(bursts[0])
    overlap = all(len(b) == size and max(s["start_s"] for s in b) <
                  min(s["end_s"] for s in b) for b in bursts)
    p95 = float(np.percentile(ttft, 95)) if ttft else None
    return dict(sessions=size, bursts=len(bursts), requests=len(samples),
                failures=len(samples)-len(valid), full_overlap=overlap,
                p50_ttft_s=float(np.median(ttft)) if ttft else None, p95_ttft_s=p95,
                qualifies=bool(overlap and len(ttft) == len(samples) and p95 < TARGET))


@contextmanager
def service(cmd, env):
    process = subprocess.Popen(cmd, cwd=ROOT, env=env)
    try:
        yield process
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def wait_ready(process, check):
    for _ in range(100):
        if process.poll() is not None:
            raise RuntimeError("Test service exited")
        try:
            if check():
                return
        except (httpx.TransportError, redis.RedisError):
            pass
        time.sleep(.15)
    raise TimeoutError("Test server unavailable")


def run_load(env, client, db, model):
    def job(name, index):
        token = jwt.encode({"sub": name+"@example.invalid", "role": "hr",
                            "exp": int(time.time()) + 3600}, env["SECRET_KEY"], algorithm="HS256")
        return dict(id=name, token=token, question=index,
                    query=QUESTIONS[index] + " Answer in one short sentence.")

    def run(plan):
        subprocess.run([sys.executable, str(HERE / "locustfile.py")], env=env, cwd=ROOT,
                       input=json.dumps(plan), text=True, check=True)
        return [json.loads(line) for line in Path(env["BENCH_SAMPLES"]).read_text().splitlines()]

    warm, = run([[job("warmup", 0)]])
    if "error" in warm[0]:
        raise RuntimeError(warm)
    loaded = client.get(OLLAMA + "/api/ps").raise_for_status().json()["models"]
    active = next(m for m in loaded if m["digest"] == model["digest"])
    result = {
        "utc": datetime.now(timezone.utc).isoformat(), "platform": platform.platform(),
        "python": platform.python_version(), "locust": version("locust"),
        "uvicorn": version("uvicorn"), "redis": db.info("server")["redis_version"],
        "ollama": client.get(OLLAMA + "/api/version").json()["version"],
        "model": model, "vram_bytes": active.get("size_vram"),
        "context": int(env["OLLAMA_NUM_CTX"]), "max_output_tokens": int(env["OLLAMA_NUM_PREDICT"]),
        "workers": 1, "role": "hr", "target_seconds": TARGET, "questions": QUESTIONS,
        "warmup": warm, "levels": [], "samples": [],
    }
    plan = list(LEVELS)
    for size, rounds in plan:
        jobs = [[job(f"s{size}-b{b}-u{u}", (b+u) % len(QUESTIONS)) for u in range(size)]
                for b in range(rounds)]
        bursts = run(jobs)
        summary = summarize(bursts)
        result["levels"].append(summary)
        result["samples"].append(bursts)
        print(summary, flush=True)
        if size == 5 and not summary["qualifies"]:
            plan.append((2, 10))
    passed = [level for level in result["levels"] if level["qualifies"]]
    result["selected"] = max(passed, key=lambda s: s["sessions"], default=None)
    result["redis_histories"] = sum(1 for _ in db.scan_iter("chat:v3:*"))
    # Global keyspace hits now include quota operations, not just cache reads.
    result["redis_answer_keys"] = sum(1 for _ in db.scan_iter("answer:v2:*"))
    print("Selected", result["selected"], flush=True)
    (HERE / "r6_r7_results.json").write_text(json.dumps(result, indent=2) + "\n")


def main():
    binary = os.environ.get("R1_REDIS_SERVER", str(ROOT / ".venv/redis-7.4.7/src/redis-server"))
    with TemporaryDirectory(dir=HERE) as tmp, httpx.Client(trust_env=False, timeout=5) as client:
        models = client.get(OLLAMA + "/api/tags").raise_for_status().json()["models"]
        model = next(m for m in models if m["name"] == MODEL)
        socket = str(Path(tmp) / "r.sock")
        env = dict(os.environ, SECRET_KEY=secrets.token_hex(32), ALGORITHM="HS256",
                   DATABASE_URL="sqlite://", DEFAULT_PASSWORD="unused", CSV_PATH="unused",
                   DATA_PATH=str(ROOT/"data"), ACCESS_TOKENS_EXPIRE_MINUTES="60",
                   REDIS_URL="unix://" + socket, MAX_HISTORY="10", RESPONSE_TTL_SECONDS="3600",
                   OLLAMA_MODEL=MODEL,
                   OLLAMA_URL=OLLAMA+"/api/generate", OLLAMA_NUM_CTX="1024", OLLAMA_NUM_PREDICT="24",
                   BENCH_HOST=HOST, BENCH_SAMPLES=str(Path(tmp)/"samples.jsonl"))
        with service([binary, "--port", "0", "--dir", tmp, "--unixsocket", socket,
                      "--unixsocketperm", "700", "--save", "", "--appendonly", "no"], env) as server:
            with redis.Redis(unix_socket_path=socket) as db:
                wait_ready(server, db.ping)
                with service([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1",
                              "--port", "18767", "--no-access-log"], env) as api:
                    wait_ready(api, lambda: client.get(HOST+"/").is_success)
                    run_load(env, client, db, model)


if __name__ == "__main__":
    main()

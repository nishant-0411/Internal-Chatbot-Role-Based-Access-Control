"""Locust users for synchronized SSE bursts. Launched by benchmarks.r6_r7."""
from locust import HttpUser, task
from locust.env import Environment
from locust.exception import StopUser
from gevent.event import Event

import json
import os
import time
from pathlib import Path


def read_events(response, start, sample):
    if response.status_code != 200 or not response.headers.get("Content-Type", "").startswith("text/event-stream"):
        raise ValueError(f"Expected SSE, HTTP {response.status_code}")
    name = None
    payload = None
    complete = False
    for line in response.iter_lines(chunk_size=1):
        if line.startswith(b"event:"):
            name = line[6:].strip()
        elif line.startswith(b"data:"):
            payload = json.loads(line[5:])
        elif not line and name:
            if complete or name == b"error":
                raise ValueError("Failed stream")
            if name == b"token":
                text = payload["text"]
                if text.strip() and "ttft_s" not in sample:
                    sample["ttft_s"] = time.perf_counter() - start
                sample["events"] += 1
            elif name == b"done":
                complete = True
            name = payload = None
    if not complete or "ttft_s" not in sample:
        raise ValueError("Empty or interrupted stream")


class ChatUser(HttpUser):
    @task
    def ask(self):
        env = self.environment
        job = env.jobs.pop()
        sample = {"id": job["id"], "question": job["question"], "events": 0}
        if not env.jobs:
            env.ready.set()
        env.ready.wait()
        headers = {"Authorization": "Bearer " + job["token"], "Accept": "text/event-stream"}
        body = {"query": job["query"], "conversation_id": job["id"]}
        start = time.perf_counter()
        sample["start_s"] = start - env.origin
        try:
            with self.client.post("/chat", json=body, headers=headers, stream=True,
                                  catch_response=True, timeout=(5, 150)) as response:
                try:
                    read_events(response, start, sample)
                except Exception as exc:
                    sample["error"] = str(exc)
                    response.failure(str(exc))
        except Exception as exc:
            sample["error"] = type(exc).__name__
        finally:
            sample["end_s"] = time.perf_counter() - env.origin
            env.samples.append(sample)
            if len(env.samples) == env.count:
                env.finished.set()
        raise StopUser()


def burst(jobs):
    env = Environment(user_classes=[ChatUser], host=os.environ["BENCH_HOST"])
    env.jobs, env.samples = list(jobs), []
    env.count = len(jobs)
    env.ready, env.finished = Event(), Event()
    runner = env.create_local_runner()
    env.origin = time.perf_counter()
    try:
        runner.start(env.count, spawn_rate=100)
        if not env.finished.wait(timeout=180):
            raise TimeoutError("Locust burst stalled")
        if env.stats.total.num_requests != env.count:
            raise RuntimeError("Missing Locust request records")
        if env.stats.total.num_failures != sum("error" in s for s in env.samples):
            raise RuntimeError("Inconsistent failure counts")
        return env.samples
    finally:
        runner.quit()


if __name__ == "__main__":
    import sys
    plan = json.load(sys.stdin)
    output = Path(os.environ["BENCH_SAMPLES"])
    with output.open("w") as file:
        for jobs in plan:
            samples = burst(jobs)
            print(json.dumps(samples), file=file, flush=True)
            print(f"{len(samples)} sessions, failures={sum('error' in s for s in samples)}, "
                  f"last TTFT={max(s.get('ttft_s', 0) for s in samples):.3f}s", flush=True)

import hashlib
import json

import numpy as np

from benchmarks import r2_r5 as bench
from benchmarks.r1 import EXPECTED, TOPICS


def test_recall_counts_one_hit_and_ignores_fourth_place():
    rows = [{"gold": {"b": "text", "c": "text"}}, {"gold": {"z": "text"}}]
    results = {0: ["a", "b", "c"], 1: ["d", "e", "f", "z"]}
    assert bench.score(rows, results) == {"hits": 1, "questions": 2, "recall_at_3_pct": 50.0}


def test_saved_retrieval_evidence(monkeypatch):
    bench.configure()
    from app.core.config import settings
    from app.services import index_builder, retrieval

    # Keep the existing application snapshot intact after loading the benchmark.
    monkeypatch.setattr(settings, "DATA_PATH", settings.DATA_PATH)
    monkeypatch.setattr(index_builder, "CHUNKS", [])
    monkeypatch.setattr(retrieval, "CHUNKS", index_builder.CHUNKS)
    monkeypatch.setattr(retrieval, "ROLE_INDEXES", {})
    monkeypatch.setattr(retrieval, "ROLE_VERSIONS", {})
    chunks, engine = bench.load_corpus()
    rows = bench.questions(chunks, engine)
    saved = json.loads((bench.HERE / "r2_r5_results.json").read_text())
    assert bench.corpus_hash(chunks) == saved["corpus_sha256"]
    assert hashlib.sha256(bench.LABELS.read_bytes()).hexdigest() == saved["labels_sha256"]
    by_id = {c["chunk_id"]: c for c in chunks}
    assert {q["role"] for q in rows} == set(EXPECTED)
    assert {by_id[k]["department"] for q in rows for k in q["gold"]} == set(TOPICS)
    for i, (row, result) in enumerate(zip(rows, saved["rankings"], strict=True)):
        assert result["question"] == i + 1
        hits = engine.retrieve(row["question"], row["role"])
        assert [c["chunk_id"] for c in hits] == result["bm25"]
        for method in ("bm25", "vector"):
            assert len(result[method]) == len(set(result[method])) <= 3
            for key in result[method]:
                assert by_id[key]["department"] in EXPECTED[row["role"]]
                assert row["role"] in by_id[key]["role_access"]
    for method in ("bm25", "vector"):
        ranking = {i: r[method] for i, r in enumerate(saved["rankings"])}
        assert bench.score(rows, ranking) == saved[method]
    samples = saved["timings"]
    assert len(samples) == saved["timed_calls"] == len(rows)*10
    assert {(s["round"], s["question"]) for s in samples} == {
        (r, q) for r in range(1, 11) for q in range(1, len(rows)+1)}
    p95 = np.percentile(np.array([s["ns"] for s in samples]) / 1e6, 95)
    assert round(float(p95), 6) == saved["bm25_ms"]["p95"]

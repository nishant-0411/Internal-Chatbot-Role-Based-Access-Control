"""Offline retrieval evaluation. Run with python -m benchmarks.r2_r5."""
import hashlib
import json
import os
import platform
import random
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

import numpy as np
from benchmarks.r1 import configure

HERE = Path(__file__).resolve().parent
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
LABELS = HERE / "questions.jsonl"


def load_corpus():
    configure()
    from app.core.config import settings
    from app.services.index_builder import build_index, CHUNKS
    from app.services import retrieval

    settings.DATA_PATH = str(HERE.parent / "data")
    build_index()
    retrieval.initialize_bm25()
    return CHUNKS, retrieval


def encoder():
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    import torch
    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(4)
    return SentenceTransformer(MODEL, revision=REVISION, device="cpu", local_files_only=True)


def encode(model, texts):
    return model.encode(texts, normalize_embeddings=True, batch_size=32,
                        convert_to_numpy=True, show_progress_bar=False)


def corpus_hash(chunks):
    records = [(c["chunk_id"], c["content"], sorted(c["role_access"])) for c in chunks]
    return hashlib.sha256(json.dumps(records).encode()).hexdigest()


def embeddings(model, chunks):
    # Optional local scratch space for reruns, never a query result cache.
    cache = HERE.parent / ".venv" / f"{REVISION}-{corpus_hash(chunks)}.npy"
    if cache.exists():
        return np.load(cache, allow_pickle=False)
    vectors = encode(model, [c["content"] for c in chunks])
    if cache.parent.is_dir():
        np.save(cache, vectors)
    return vectors


def questions(chunks, retrieval):
    rows = [json.loads(line) for line in LABELS.read_text().splitlines()]
    by_id = {c["chunk_id"]: c for c in chunks}
    if len(by_id) != len(chunks) or len({q["question"] for q in rows}) != len(rows):
        raise ValueError("Duplicate chunk IDs or questions")
    allowed = {role: {c["chunk_id"] for c in subset}
               for role, (_, subset) in retrieval.ROLE_INDEXES.items()}
    for row in rows:
        if not row["gold"]:
            raise ValueError(row)
        for key, evidence in row["gold"].items():
            if (key not in allowed[row["role"]] or not evidence
                    or evidence not in by_id[key]["content"]):
                raise ValueError(f"Invalid or inaccessible label: {row}")
    return rows


def vector_search(rows, retrieval, chunks):

    model = encoder()
    vectors = embeddings(model, chunks)
    queries = encode(model, [q["question"] for q in rows])
    import faiss
    faiss.omp_set_num_threads(1)
    positions = {c["chunk_id"]: i for i, c in enumerate(chunks)}
    results = {}
    for role in sorted({q["role"] for q in rows}):
        # Both rankers receive the exact same ordered, authorized candidate IDs.
        _, candidates = retrieval.ROLE_INDEXES[role]
        ids = [c["chunk_id"] for c in candidates]
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors[[positions[k] for k in ids]])
        for i, q in enumerate(rows):
            if q["role"] == role:
                _, hits = index.search(queries[i:i+1], 3)
                results[i] = [ids[n] for n in hits[0] if n >= 0]
    return results


def timed_search(rows, retrieval):
    rng = random.Random(42)
    ranking, samples = {}, []
    order = list(range(len(rows)))
    for run in range(11):
        rng.shuffle(order)
        for i in order:
            query, role = rows[i]["question"], rows[i]["role"]
            start = perf_counter_ns()
            hits = retrieval.retrieve(query, role, top_k=3)
            elapsed = perf_counter_ns() - start
            ids = [c["chunk_id"] for c in hits]
            if run == 0:
                ranking[i] = ids
            else:
                if ranking[i] != ids:
                    raise ValueError("Unstable ranking")
                samples.append({"round": run, "question": i+1, "ns": elapsed})
    return ranking, samples


def score(rows, ranking):
    hits = sum(bool(set(row["gold"]).intersection(ranking[i][:3]))
               for i, row in enumerate(rows))
    return {"hits": hits, "questions": len(rows), "recall_at_3_pct": round(100*hits/len(rows), 2)}


def main():
    chunks, retrieval = load_corpus()
    rows = questions(chunks, retrieval)
    bm25, samples = timed_search(rows, retrieval)
    vector = vector_search(rows, retrieval, chunks)
    latency = np.array([s["ns"] for s in samples]) / 1e6
    metrics = {
        "utc": datetime.now(timezone.utc).isoformat(), "platform": platform.platform(),
        "python": platform.python_version(),
        "versions": {p: version(p) for p in ("numpy", "rank-bm25", "torch", "faiss-cpu",
                                             "sentence-transformers", "transformers")},
        "model": MODEL, "revision": REVISION, "device": "cpu",
        "corpus_sha256": corpus_hash(chunks), "chunks": len(chunks),
        "labels_sha256": hashlib.sha256(LABELS.read_bytes()).hexdigest(),
        "candidates": {role: len(retrieval.ROLE_INDEXES[role][1])
                       for role in sorted({q["role"] for q in rows})},
        "timed_calls": len(samples), "warmup_calls": len(rows),
        "bm25_ms": {f"p{p}": round(float(np.percentile(latency, p)), 6) for p in (50, 95, 99)},
        "bm25": score(rows, bm25), "vector": score(rows, vector),
    }
    print(json.dumps(metrics, indent=2))
    metrics["rankings"] = [{"question": i+1, "bm25": bm25[i], "vector": vector[i]}
                           for i in range(len(rows))]
    metrics["timings"] = samples
    (HERE / "r2_r5_results.json").write_text(json.dumps(metrics, indent=2) + "\n")


if __name__ == "__main__":
    main()

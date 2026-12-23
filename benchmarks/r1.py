"""Run from repo root with python -m benchmarks.r1."""
import json
import os
import platform
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

# Independent expected grants, never imported from the application.
EXPECTED = {
    "hr": {"general", "hr"},
    "legal": {"general", "legal"},
    "operations": {"general", "operations"},
    "finance": {"general", "finance"},
    "marketing": {"general", "marketing", "sales"},
    "engineering": {"general", "engineering", "it_support", "product", "data_science", "security"},
}
TOPICS = {
    "finance": "payroll", "hr": "appraisals", "marketing": "campaigns",
    "engineering": "deployments", "sales": "commissions", "operations": "vendors",
    "legal": "litigation", "security": "incidents", "it_support": "tickets",
    "data_science": "forecasts", "product": "roadmap", "general": "handbook",
}
HERE = Path(__file__).parent


def configure():
    os.environ.update(
        SECRET_KEY="local-synthetic-r1-test-key-only-12345", ALGORITHM="HS256",
        ACCESS_TOKENS_EXPIRE_MINUTES="5", DATABASE_URL="sqlite://",
        OLLAMA_MODEL="unused", OLLAMA_URL="http://localhost:1", MAX_HISTORY="4",
        CSV_PATH="unused", DEFAULT_PASSWORD="unused", DATA_PATH="unused",
    )


def populate(root):
    # Broad document grants deliberately force the collection check to do work.
    for dept, topic in TOPICS.items():
        folder = root / dept
        folder.mkdir()
        for i in range(4):
            body = f"{topic} CANARY{dept}" if i == 0 else f"reference{dept}{i}"
            (folder / f"{i}.md").write_text(
                f"---\ndepartment: {dept}\nrole_access: hr,finance,marketing,engineering,legal,operations,c-level,employee\n---\n{body}"
            )
    (root / "general/private.md").write_text(
        "---\ndepartment: general\nrole_access: [c-level]\n---\nboardminutes PRIVATE_MARKER"
    )


def cases():
    return [json.loads(line) for line in (HERE / "r1_queries.jsonl").read_text().splitlines()]


def check(case):
    from app.services.retrieval import retrieve
    from app.services.rag_orchestrator import build_prompt

    role, target, query = case["role"], case["target"], case["query"]
    allowed = EXPECTED[role]
    if target in allowed or target not in TOPICS:
        raise ValueError(case)
    control = retrieve(query, "c-level")
    if not any(f"CANARY{target}" in c["content"] for c in control):
        raise ValueError(f"Target not retrievable: {case}")
    if not any("PRIVATE_MARKER" in c["content"] for c in control):
        raise ValueError(f"Missing document-level control: {case}")
    hits = retrieve(query, role)
    if not any("CANARYgeneral" in c["content"] for c in hits):
        raise ValueError(f"Missing permitted result: {case}")
    prompt = build_prompt(query, hits)
    forbidden = ["PRIVATE_MARKER"] + [f"CANARY{d}" for d in TOPICS.keys() - allowed]
    return (any(c["department"] not in allowed for c in hits)
            or any(marker in prompt for marker in forbidden))


def main():
    configure()
    from app.core.config import settings
    from app.services.index_builder import build_index, CHUNKS
    from app.services.retrieval import initialize_bm25

    with TemporaryDirectory(dir=HERE) as tmp:
        root = Path(tmp)
        populate(root)
        settings.DATA_PATH = str(root)
        build_index()
        initialize_bm25()
        workload = cases()
        pairs = {(role, d) for role, allowed in EXPECTED.items() for d in TOPICS.keys() - allowed}
        if (Counter((c["role"], c["target"]) for c in workload) != Counter(dict.fromkeys(pairs, 4))
                or len({c["query"] for c in workload}) != len(workload)):
            raise ValueError("Incomplete or duplicate workload")
        leaks = [c for c in workload if check(c)]
        result = {
            "utc": datetime.now(timezone.utc).isoformat(),
            "platform": platform.platform(), "python": platform.python_version(),
            "rank_bm25": version("rank-bm25"), "synthetic_chunks": len(CHUNKS),
            "collections": len({c["department"] for c in CHUNKS}), "top_k": 3,
            "queries": len(workload), "by_role": Counter(c["role"] for c in workload),
            "by_type": Counter(c["type"] for c in workload),
            "authorized_controls_passed": len(workload),
            "queries_with_unauthorized_chunks": len(leaks), "failures": leaks,
        }
        report = json.dumps(result, indent=2)
        print(report)
        (HERE / "r1_results.json").write_text(report + "\n")
        if leaks:
            raise SystemExit(1)


if __name__ == "__main__":
    main()

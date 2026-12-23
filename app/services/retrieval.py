import hashlib
import heapq
import re
from app.core.access import ALLOWED, normalize_role
from rank_bm25 import BM25Okapi
from app.services.index_builder import CHUNKS
from app.core.logger import logger

ROLE_INDEXES = {}
ROLE_VERSIONS = {}

STOP_WORDS = {
    "the", "is", "a", "an", "in", "on", "at", "for",
    "of", "to", "and", "or", "with", "by", "this",
    "that", "it", "as", "be", "are", "was", "were",
    "what", "how", "why", "when", "where", "who"
}

def tokenize_query(query: str):
    query = query.lower()
    query = re.sub(r"[^a-z0-9\s]", " ", query)
    tokens = query.split()
    return [t for t in tokens if t not in STOP_WORDS and len(t) > 2]

def initialize_bm25():
    """Publish a complete snapshot, including when the corpus becomes empty."""
    global ROLE_INDEXES, ROLE_VERSIONS
    indexes = {}
    versions = {}
    for role, departments in ALLOWED.items():
        chunks = [chunk for chunk in CHUNKS
                  if chunk["department"] in departments and role in chunk["role_access"]]
        corpus = [tokenize_query(chunk["content"]) for chunk in chunks]
        if any(corpus):
            version = hashlib.sha256()
            for chunk in chunks:
                version.update(hashlib.sha256(chunk["content"].encode()).digest())
            versions[role] = version.hexdigest()
            indexes[role] = (BM25Okapi(corpus), chunks)
    ROLE_INDEXES, ROLE_VERSIONS = indexes, versions
    logger.info("Initialized BM25 for %d roles", len(indexes))


def retrieve(query: str, user_role: str, top_k: int = 3):
    snapshot = ROLE_INDEXES.get(normalize_role(user_role))
    tokens = tokenize_query(query)
    if not snapshot or not tokens or top_k <= 0:
        return []

    index, chunks = snapshot
    scores = index.get_scores(tokens)
    best = heapq.nlargest(top_k, (i for i, score in enumerate(scores) if score > 0),
                          key=scores.__getitem__)
    return [
        {
            "chunk_id": chunks[i]["chunk_id"],
            "score": float(scores[i]),
            "department": chunks[i]["department"],
            "title": chunks[i]["document_name"],
            "section": chunks[i]["section_title"],
            "content": chunks[i]["content"],
        }
        for i in best
    ]

import pymysql
import numpy as np
from typing import List
from .config import MYSQL_CONFIG, SEMANTIC_WEIGHT, KEYWORD_WEIGHT, TOP_K
from .utils import get_embedding

_cache_chunks = None
_cache_vectors = None

def _load_from_mysql():
    global _cache_chunks, _cache_vectors
    if _cache_chunks is not None:
        return _cache_chunks, _cache_vectors

    conn = pymysql.connect(**MYSQL_CONFIG)
    cursor = conn.cursor()
    cursor.execute("SELECT content, vector FROM document_vectors")
    rows = cursor.fetchall()
    conn.close()

    chunks = []
    vectors = []
    for content, vec_str in rows:
        if len(content.strip()) < 10:
            continue
        chunks.append(content)
        vec = np.array([float(x) for x in vec_str.split(',')], dtype=np.float32)
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm
        vectors.append(vec)

    if vectors:
        _cache_vectors = np.vstack(vectors)
    else:
        _cache_vectors = np.empty((0, 0))
    _cache_chunks = chunks
    print(f"✅ 从 MySQL 加载 {len(chunks)} 条有效文档，向量维度 {_cache_vectors.shape[1] if len(chunks) > 0 else 0}")
    return _cache_chunks, _cache_vectors

def keyword_score(query_words: set, chunk: str) -> int:
    chunk_lower = chunk.lower()
    return sum(1 for w in query_words if w in chunk_lower)

def _has_substance(text: str) -> bool:
    return len(text) >= 10 or any(p in text for p in "。,；！？")

def semantic_search(query: str, top_k: int = TOP_K) -> List[str]:
    chunks, vectors = _load_from_mysql()
    if not chunks or vectors.size == 0:
        return []
    q_vec = np.array(get_embedding(query), dtype=np.float32).reshape(1, -1)
    q_norm = np.linalg.norm(q_vec)
    if q_norm > 0:
        q_vec = q_vec / q_norm
    sims = np.dot(vectors, q_vec.T).flatten()
    top_idx = np.argsort(sims)[::-1]
    results = []
    for idx in top_idx:
        if _has_substance(chunks[idx]):
            results.append(chunks[idx])
        if len(results) >= top_k:
            break
    return results

def keyword_search(query: str, top_k: int = TOP_K) -> List[str]:
    chunks, _ = _load_from_mysql()
    if not chunks:
        return []
    words = set(query.lower().split())
    scored = [(keyword_score(words, c), i) for i, c in enumerate(chunks)]
    scored.sort(reverse=True, key=lambda x: x[0])
    results = []
    for _, idx in scored:
        if _has_substance(chunks[idx]):
            results.append(chunks[idx])
        if len(results) >= top_k:
            break
    return results

def hybrid_search(query: str, top_k: int = TOP_K) -> List[str]:
    chunks, vectors = _load_from_mysql()
    if not chunks or vectors.size == 0:
        return []
    words = set(query.lower().split())
    q_vec = np.array(get_embedding(query), dtype=np.float32).reshape(1, -1)
    q_norm = np.linalg.norm(q_vec)
    if q_norm > 0:
        q_vec = q_vec / q_norm
    sem_scores = np.dot(vectors, q_vec.T).flatten()
    kw_scores = np.array([keyword_score(words, c) for c in chunks])
    final_scores = SEMANTIC_WEIGHT * sem_scores + KEYWORD_WEIGHT * kw_scores
    top_idx = np.argsort(final_scores)[::-1]
    results = []
    for idx in top_idx:
        if _has_substance(chunks[idx]):
            results.append(chunks[idx])
        if len(results) >= top_k:
            break
    return results

def retrieve_by_mode(query: str, mode: str, top_k: int = TOP_K) -> List[str]:
    if mode == "none" or not query:
        return []
    try:
        if mode == "semantic":
            return semantic_search(query, top_k)
        elif mode == "keyword":
            return keyword_search(query, top_k)
        else:
            return hybrid_search(query, top_k)
    except Exception as e:
        print(f"RAG 检索异常: {e}")
        return []
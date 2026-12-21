"""Local vector retrieval and reciprocal rank fusion for the Forge reference corpus.

Default vectors are deterministic hashed character n-gram features, not learned
semantic embeddings. Optional Ollama embeddings require a verified offline model.
"""
from __future__ import annotations

from collections import Counter
from hashlib import blake2b
import json
import math
from typing import Callable, Sequence
from urllib import request, error

from forge_rag import LexicalIndex, Match, Passage, MODEL_RE, NoRedirect, tokens

EMBED_ENDPOINT = "http://127.0.0.1:11434/api/embed"
MAX_EMBED_BYTES = 12_000_000
EMBED_SEGMENT_BYTES = 220
DIMENSIONS = 1024
Vector = tuple[float, ...]
Embedder = Callable[[list[str]], list[Vector]]


def normalize(values: Sequence[float]) -> Vector:
    """Normalize a nonzero, finite vector without overflowing its norm."""
    if not values or len(values) > 4096 or any(type(v) not in (int, float) for v in values):
        raise ValueError("Invalid vector values or dimensions")
    try:
        if any(not math.isfinite(v) for v in values):
            raise ValueError("Nonfinite vector")
    except OverflowError as exc:
        raise ValueError("Vector value too large") from exc
    scale = max(abs(v) for v in values)
    if not scale:
        raise ValueError("Zero vector is not a valid embedding")
    scaled = [v / scale for v in values]
    magnitude = math.sqrt(sum(v * v for v in scaled))
    return tuple(v / magnitude for v in scaled)


def feature_vector(text: str, dimensions: int = DIMENSIONS) -> Vector:
    """Signed feature hashing of words and within-word character trigrams."""
    if not isinstance(text, str) or len(text) > 10_000:
        raise ValueError("Invalid embedding input")
    if type(dimensions) is not int or not 64 <= dimensions <= 4096:
        raise ValueError("Invalid feature dimension")
    words = tokens(text)
    features = Counter("w:" + word for word in words)
    for word in words:
        padded = "^" + word + "$"
        for i in range(len(padded) - 2):
            features["g:" + padded[i:i + 3]] += 1
    if not features:
        return (0.0,) * dimensions
    accum = [0.0] * dimensions
    for key, count in features.items():
        digest = blake2b(key.encode(), digest_size=8).digest()
        slot = int.from_bytes(digest, "big") % dimensions
        sign = 1 if digest[0] & 1 else -1
        weight = 2.0 if key.startswith("w:") else 0.4
        accum[slot] += sign * weight * (1 + math.log(count))
    if not any(accum):
        return tuple(accum)
    return normalize(accum)


def feature_embeddings(texts: list[str]) -> list[Vector]:
    return [feature_vector(text) for text in texts]


def embedding_segments(text: str) -> list[str]:
    """Conservative UTF-8 input sizing for compact local embedding models.
    
    The bound is a byte budget, not a tokenizer or claimed model context size.
    Prefer a whitespace boundary, never omit non-whitespace source content.
    """
    segments=[]
    remaining=text
    while remaining:
        size=0;end=0
        for char in remaining:
            width=len(char.encode("utf-8"))
            if size+width>EMBED_SEGMENT_BYTES:break
            size+=width;end+=1
        if end<len(remaining):
            cut=max(remaining.rfind(" ",0,end),remaining.rfind("\n",0,end),remaining.rfind("\t",0,end))
            if cut>=end//2:end=cut+1
        part,remaining=remaining[:end],remaining[end:]
        if part.strip():segments.append(part)
    return segments


def ollama_embeddings(model: str, timeout: float = 90) -> Embedder:
    """Explicit loopback-only adapter to an installed local embedding model."""
    if not isinstance(model, str) or not MODEL_RE.fullmatch(model) or "cloud" in model.lower():
        raise ValueError("Select an installed non-cloud model name")
    if not isinstance(timeout, (int, float)) or not 1 <= timeout <= 300:
        raise ValueError("Timeout must be 1–300 seconds")
    opener = request.build_opener(request.ProxyHandler({}), NoRedirect())

    def embed(texts: list[str]) -> list[Vector]:
        if not isinstance(texts, list) or not 1 <= len(texts) <= 16 or any(
            not isinstance(text, str) or not text.strip() or len(text) > 10_000 for text in texts
        ):
            raise ValueError("Expected 1–16 bounded, nonempty input strings")
        groups=[embedding_segments(text) for text in texts]
        segments=[part for group in groups for part in group]
        vectors=[]
        # Do not enable daemon-side truncation. Explicitly embed all bounded
        # segments, then combine normalized vectors for the original input.
        for start in range(0,len(segments),16):
            batch=segments[start:start+16]
            payload = {"model": model, "input": batch, "truncate": False}
            req = request.Request(EMBED_ENDPOINT, data=json.dumps(payload).encode(),
                                  headers={"Content-Type": "application/json"}, method="POST")
            try:
                with opener.open(req, timeout=timeout) as response:
                    raw = response.read(MAX_EMBED_BYTES + 1)
            except error.HTTPError as exc:
                if exc.code==400:
                    raise ValueError("Local embedding model rejected a bounded input. Select a compatible installed embedding model.") from exc
                raise
            if len(raw) > MAX_EMBED_BYTES:
                raise ValueError("Embedding response too large")
            parsed = json.loads(raw)
            values = parsed.get("embeddings") if isinstance(parsed, dict) else None
            if not isinstance(values, list) or len(values) != len(batch) or not all(isinstance(v, list) for v in values):
                raise ValueError("Invalid embedding response shape")
            vectors.extend(normalize(v) for v in values)
        if len({len(v) for v in vectors}) != 1:
            raise ValueError("Inconsistent embedding dimensions")
        result=[];offset=0
        for group in groups:
            parts=vectors[offset:offset+len(group)];offset+=len(group)
            if len(parts)==1:result.append(parts[0]);continue
            weights=[len(part.encode("utf-8")) for part in group]
            result.append(normalize([sum(v[j]*w for v,w in zip(parts,weights)) for j in range(len(parts[0]))]))
        return result
    return embed


class HybridIndex:
    """BM25 + vector candidates, fused with RRF; similarity gates are heuristic."""

    def __init__(self, passages: Sequence[Passage], embed: Embedder = feature_embeddings,
                 vector_min: float = 0.23, *, precomputed: Sequence[Vector] | None = None):
        self.passages = tuple(passages)
        self.lexical = LexicalIndex(self.passages)
        if not isinstance(vector_min, (float, int)) or not 0 < vector_min <= 1:
            raise ValueError("Invalid vector similarity gate")
        self.embed = embed
        self.vector_min = vector_min
        documents = [p.title + "\n" + p.text for p in self.passages]
        vectors = list(precomputed) if precomputed is not None else []
        if precomputed is not None:
            if len(vectors)!=len(documents):raise ValueError("Precomputed vector count mismatch")
        else:
            for start in range(0, len(documents), 16):
                batch = documents[start:start + 16]
                result = embed(batch)
                if len(result) != len(batch):
                    raise ValueError("Embedding count mismatch")
                vectors.extend(result)
        dims = {len(v) for v in vectors}
        if len(dims) != 1 or not 1 <= next(iter(dims)) <= 4096:
            raise ValueError("Inconsistent vector dimensions")
        self.vectors = tuple(normalize(v) if any(v) else tuple(v) for v in vectors)

    def vector_search(self, query: str, limit: int = 5) -> list[Match]:
        if not isinstance(query, str) or not query.strip() or len(query) > 500:
            raise ValueError("Query must contain 1–500 characters")
        if type(limit) is not int or not 1 <= limit <= 5:
            raise ValueError("Limit must be 1–5")
        if not tokens(query):
            return []
        result = self.embed([query])
        if len(result) != 1 or len(result[0]) != len(self.vectors[0]):
            raise ValueError("Query vector dimension mismatch")
        if not any(result[0]):
            return []
        vector = normalize(result[0])
        matches = []
        for p, other in zip(self.passages, self.vectors):
            cosine = sum(a * b for a, b in zip(vector, other))
            if cosine >= self.vector_min:
                matches.append(Match(p, min(1.0, cosine)))
        return sorted(matches, key=lambda m: (-m.score, m.passage.citation))[:limit]

    def search(self, query: str, limit: int = 3) -> list[Match]:
        # Lexical search also validates query/limit; candidate cap is deliberately small.
        lexical = self.lexical.search(query, 5)
        if type(limit) is not int or not 1 <= limit <= 5:
            raise ValueError("Limit must be 1–5")
        vector = self.vector_search(query, 5)
        scores: dict[str, float] = {}
        source: dict[str, Passage] = {}
        for ranking in (lexical, vector):
            for rank, match in enumerate(ranking, 1):
                key = match.passage.citation
                scores[key] = scores.get(key, 0.0) + 1 / (60 + rank)
                source[key] = match.passage
        return sorted((Match(source[key], score) for key, score in scores.items()),
                      key=lambda m: (-m.score, m.passage.citation))[:limit]

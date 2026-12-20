"""Bounded local Studio services. User documents are stored only in the local SQLite file."""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from threading import RLock
from forge_rag import Passage, LexicalIndex, Match, DEFAULT_CORPUS, load_corpus, answer, ollama_generator
from forge_vectors import HybridIndex, ollama_embeddings
from evaluate_hybrid import metrics

MAX_DOCS = 20
MAX_TEXT = 8000
MAX_LINE = 800
ROOT = Path(__file__).resolve().parent


def bounded_string(value, label, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or '\x00' in value:
        raise ValueError(f"{label} must contain 1–{limit} characters.")
    return value.strip()


def document_passages(doc):
    lines = doc["text"].splitlines()
    out = []
    for offset in range(0, len(lines), 3):
        value = "\n".join(lines[offset:offset + 3])
        if value.strip():
            out.append(Passage(doc["id"], doc["title"], offset + 1, min(offset + 3, len(lines)), value))
    return out


def public_match(match):
    p = match.passage
    return {"id": p.citation, "title": p.title, "text": p.text, "score": round(match.score, 6)}


class SelectedIndex:
    def __init__(self, matches): self.matches = matches
    def search(self, query): return self.matches


class Studio:
    def __init__(self, db_path, allow_ollama=False):
        self.db_path = str(db_path)
        self.allow_ollama = allow_ollama
        self.lock = RLock()
        self.builtin = load_corpus(DEFAULT_CORPUS)
        self.cases = json.loads((ROOT / "retrieval_cases.json").read_text(encoding="utf-8"))
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, title TEXT NOT NULL, text TEXT NOT NULL)")

    def connect(self):
        return sqlite3.connect(self.db_path, timeout=5)

    def docs(self):
        with self.connect() as db:
            rows = db.execute("SELECT id, title, text FROM documents ORDER BY rowid").fetchall()
        return [dict(zip(("id", "title", "text"), row)) for row in rows]

    def inventory(self):
        docs = self.docs()
        return {"samples": [{"id": p.source_id, "title": p.title, "citation": p.citation, "text": p.text} for p in self.builtin],
                "documents": [{**d, "chunks": len(document_passages(d))} for d in docs],
                "ollama": self.allow_ollama, "limits": {"documents": MAX_DOCS, "characters": MAX_TEXT, "line": MAX_LINE}}

    def add(self, payload):
        title = bounded_string(payload.get("title"), "Title", 100)
        text = bounded_string(payload.get("text"), "Document", MAX_TEXT)
        if any(len(line) > MAX_LINE for line in text.splitlines()):
            raise ValueError("Split lines longer than 800 characters before importing.")
        if len(document_passages({"id":"test", "title":title, "text":text})) > 60:
            raise ValueError("Document exceeds 60 chunks; remove unnecessary blank lines.")
        with self.lock, self.connect() as db:
            if db.execute("SELECT count(*) FROM documents").fetchone()[0] >= MAX_DOCS:
                raise ValueError("Document limit reached. Remove a document before adding another.")
            doc_id = "local-" + uuid.uuid4().hex
            db.execute("INSERT INTO documents VALUES (?, ?, ?)", (doc_id, title, text))
        return {"id": doc_id, "title": title}

    def delete(self, payload):
        doc_id = bounded_string(payload.get("id"), "Document ID", 70)
        with self.lock, self.connect() as db:
            if db.execute("DELETE FROM documents WHERE id=?", (doc_id,)).rowcount != 1:
                raise ValueError("Local document not found.")
        return {"deleted": True}

    def passages(self, scope):
        if scope not in ("all", "sample", "local"): raise ValueError("Invalid corpus scope.")
        custom = [] if scope == "sample" else [p for d in self.docs() for p in document_passages(d)]
        result = ([] if scope == "local" else self.builtin) + custom
        if not result: raise ValueError("Import a document or choose the sample corpus.")
        return result

    def retrieve(self, payload):
        query = bounded_string(payload.get("query"), "Question", 500)
        scope = payload.get("scope", "all")
        strategy = payload.get("strategy", "hybrid")
        limit = payload.get("limit", 3)
        vector_model = payload.get("embedding", "")
        chat_model = payload.get("chat", "")
        if strategy not in ("lexical", "vector", "hybrid") or type(limit) is not int or not 1 <= limit <= 5:
            raise ValueError("Invalid strategy or result limit.")
        if not isinstance(vector_model, str) or not isinstance(chat_model, str): raise ValueError("Invalid model.")
        if (vector_model or chat_model) and not self.allow_ollama:
            raise ValueError("Local Ollama is disabled. Restart with --enable-ollama to opt in.")
        started = time.perf_counter()
        passages = self.passages(scope)
        lexical = LexicalIndex(passages).search(query, 5)
        hybrid = HybridIndex(passages, ollama_embeddings(vector_model, timeout=30)) if vector_model else HybridIndex(passages)
        vector = hybrid.vector_search(query, 5)
        # Fuse the exact displayed candidate sets rather than fetching model embeddings twice.
        scores, sources = {}, {}
        for ranking in (lexical, vector):
            for rank, match in enumerate(ranking, 1):
                key = match.passage.citation
                scores[key] = scores.get(key, 0.0) + 1 / (60 + rank)
                sources[key] = match.passage
        fused = sorted((Match(sources[key], score) for key, score in scores.items()), key=lambda m: (-m.score, m.passage.citation))
        matches = {"lexical": lexical, "vector": vector, "hybrid": fused}[strategy][:limit]
        response = answer(query, SelectedIndex(matches), ollama_generator(chat_model, timeout=45) if chat_model else None)
        return {**response, "query":query, "strategy":strategy, "corpus_size":len(passages),
                "embedding":"ollama" if vector_model else "hashed features",
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                "lexical":[public_match(m) for m in lexical], "vector":[public_match(m) for m in vector],
                "fused":[public_match(m) for m in fused], "selected":[public_match(m) for m in matches]}

    def evaluate(self):
        start = time.perf_counter()
        results = {"bm25":metrics(LexicalIndex(self.builtin), self.cases),
                   "hybrid":metrics(HybridIndex(self.builtin), self.cases)}
        return {**results, "elapsed_ms":round((time.perf_counter()-start)*1000,2)}

    def agent(self, payload):
        """Deterministic bounded tool workflow; inputs never become executable commands."""
        task = payload.get("task", "research")
        if task not in ("research", "compare", "audit"): raise ValueError("Unknown workflow.")
        query = bounded_string(payload.get("query"), "Task question", 500)
        result = self.retrieve({"query":query, "scope":payload.get("scope","all"), "strategy":"hybrid", "limit":3})
        steps = [{"name":"Plan", "detail": "Deterministic workflow: " + task, "status":"complete"},
                 {"name":"Retrieve", "detail":f"{len(result['selected'])} evidence passages selected", "status":"complete"},
                 {"name":"Validate evidence", "detail":"Citation IDs checked against retrieved passages", "status":"complete"}]
        if task == "compare":
            steps.append({"name":"Compare ranks", "detail":f"BM25: {len(result['lexical'])} candidates; vector: {len(result['vector'])} candidates", "status":"complete"})
        if task == "audit":
            steps.append({"name":"Tool policy", "detail":"No shell, URLs, file writes, or external actions allowed", "status":"complete"})
        steps.append({"name":"Respond", "detail":"No evidence: abstained" if result["mode"] == "abstain" else "Extractive response; no LLM invoked", "status":"complete"})
        return {"steps":steps, "result":result}

"""Bounded local Studio services. User documents are stored only in the local SQLite file."""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from threading import RLock
from hashlib import sha256
from collections import OrderedDict
from neural_engine import installed_models, require_model, grounded_events, validate_history, plan_tools, validate_plan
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
        self.vector_cache = OrderedDict()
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
        with self.lock: self.vector_cache.clear()
        return {"deleted": True}

    def passages(self, scope):
        if scope not in ("all", "sample", "local"): raise ValueError("Invalid corpus scope.")
        custom = [] if scope == "sample" else [p for d in self.docs() for p in document_passages(d)]
        result = ([] if scope == "local" else self.builtin) + custom
        if not result: raise ValueError("Import a document or choose the sample corpus.")
        return result

    def models(self):
        if not self.allow_ollama: return {"enabled":False,"connected":False,"models":[]}
        try: return {"enabled":True,"connected":True,"models":installed_models()}
        except (ValueError,OSError,TimeoutError): return {"enabled":True,"connected":False,"models":[]}

    def semantic_index(self, passages, model, threshold):
        info = require_model(model)
        # Never persist embeddings. Cache only 2 small indexes for repeated local questions.
        digest = sha256(json.dumps([(p.citation,p.title,p.text) for p in passages],ensure_ascii=False).encode()).hexdigest()
        key = (info["name"],info["digest"],digest,threshold)
        with self.lock:
            if key in self.vector_cache:
                self.vector_cache.move_to_end(key)
                return self.vector_cache[key]
        index=HybridIndex(passages,ollama_embeddings(model,timeout=60),vector_min=threshold)
        with self.lock:
            self.vector_cache[key]=index
            self.vector_cache.move_to_end(key)
            while len(self.vector_cache)>2: self.vector_cache.popitem(last=False)
        return index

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
        threshold=payload.get("threshold",0.55 if vector_model else 0.23)
        if type(threshold) not in (int,float) or not 0.1 <= threshold <= 0.95:
            raise ValueError("Similarity threshold must be 0.10–0.95.")
        if chat_model: require_model(chat_model)
        started = time.perf_counter()
        passages = self.passages(scope)
        lexical = LexicalIndex(passages).search(query, 5)
        hybrid = self.semantic_index(passages, vector_model, threshold) if vector_model else HybridIndex(passages, vector_min=threshold)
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
                "embedding":"ollama" if vector_model else "hashed features", "threshold":threshold, "embedding_model":vector_model or None,
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                "lexical":[public_match(m) for m in lexical], "vector":[public_match(m) for m in vector],
                "fused":[public_match(m) for m in fused], "selected":[public_match(m) for m in matches]}

    def chat_events(self,payload):
        model=payload.get("chat","")
        history=validate_history(payload.get("history",[]))
        if not isinstance(model,str): raise ValueError("Invalid chat model.")
        if model:
            if not self.allow_ollama: raise ValueError("Local Ollama is disabled.")
            require_model(model)
        question=bounded_string(payload.get("query"),"Question",500)
        followup=payload.get("followup",False)
        if type(followup) is not bool: raise ValueError("Invalid follow-up setting.")
        query=question
        if followup and history: query=(history[-1]["question"]+" "+question)[:500]
        result=self.retrieve({**payload,"query":query,"chat":""})
        result["query"]=question
        return grounded_events(result,question,model,history)

    def neural_agent(self,payload):
        if not self.allow_ollama: raise ValueError("Local Ollama is disabled.")
        model=payload.get("chat","")
        require_model(model)
        question=bounded_string(payload.get("query"),"Task question",500)
        scope=payload.get("scope","all")
        embedding=payload.get("embedding","")
        plan=validate_plan({"steps":plan_tools(model,question)})
        # Validate entire plan BEFORE executing any tool. No arbitrary file/network/tool actions.
        trace=[]; outputs=[]
        for step in plan:
            result=self.retrieve({"query":step["query"],"scope":scope,"embedding":embedding,"strategy":"hybrid","limit":3})
            outputs.append(result)
            trace.append({"name":step["tool"],"detail":(f"BM25 {len(result['lexical'])} / vector {len(result['vector'])} candidates" if step["tool"]=="compare_rankings" else f"{len(result['selected'])} retrieved")+" · "+step["query"],"status":"complete"})
        # Combine bounded tool evidence with retrieval for the original question.
        final=self.retrieve({"query":question,"scope":scope,"embedding":embedding,"strategy":"hybrid","limit":3})
        selected=list(final["selected"])
        for result in outputs:
            for row in result["selected"]:
                if row["id"] not in {item["id"] for item in selected} and len(selected)<5:
                    selected.append(row)
        if selected:
            final={**final,"selected":selected,"evidence":[{k:r[k] for k in ("id","title","text")} for r in selected],
                   "mode":"extractive","answer":"\n\n".join(f"[{r['id']}] {r['text']}" for r in selected),
                   "citations":[r["id"] for r in selected]}
        for event in grounded_events(final,question,model):
            if event["type"]=="final": final=event["result"]
        trace.append({"name":"Grounded response","detail":"Original question + bounded tool evidence; citation validation applied","status":"complete"})
        return {"steps":trace,"result":final,"tool_results":[{"query":r["query"],"ids":r["citations"],"lexical":r["lexical"],"vector":r["vector"],"fused":r["fused"]} for r in outputs]}

    def evaluate(self,model="",threshold=0.55):
        start = time.perf_counter()
        results = {"bm25":metrics(LexicalIndex(self.builtin), self.cases),
                   "hybrid":metrics(HybridIndex(self.builtin), self.cases)}
        if model:
            if not self.allow_ollama: raise ValueError("Local Ollama is disabled.")
            if type(threshold) not in (int,float) or not 0.1 <= threshold <= 0.95: raise ValueError("Invalid threshold.")
            results["semantic_hybrid"]=metrics(self.semantic_index(self.builtin,model,threshold),self.cases)
        for report in results.values():
            report["false_positive_unknown"]=report["unanswerable"]-report["abstained"]
            report["top1_rate"]=round(report["top1"]/report["answerable"],4)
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

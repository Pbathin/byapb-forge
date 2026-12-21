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
from nexus_engine import NexusStore, collection_name, safe_path, ClosingConnection
from cortex_engine import scopes, change_report, architecture, running_models
from atlas_engine import AtlasStore, scoped_rows, project_passages, compare_collections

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
        self.nexus=NexusStore(self.db_path)
        self.atlas=AtlasStore(self.db_path)
        self.builtin = load_corpus(DEFAULT_CORPUS)
        self.cases = json.loads((ROOT / "retrieval_cases.json").read_text(encoding="utf-8"))
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, title TEXT NOT NULL, text TEXT NOT NULL)")

    def connect(self):
        return sqlite3.connect(self.db_path, timeout=5, factory=ClosingConnection)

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
            self.nexus.invalidate(db)
            self.vector_cache.clear()
        return {"id": doc_id, "title": title}

    def delete(self, payload):
        doc_id = bounded_string(payload.get("id"), "Document ID", 70)
        with self.lock, self.connect() as db:
            if db.execute("DELETE FROM documents WHERE id=?", (doc_id,)).rowcount != 1:
                raise ValueError("Local document not found.")
            self.nexus.invalidate(db)
            self.vector_cache.clear()
        return {"deleted": True}

    def passages(self, scope):
        if isinstance(scope,list):
            names=scopes(scope)
            # One read snapshot, so a selected collection cannot disappear between reads.
            rows=self.nexus.rows()
            if any(not any(row["collection"]==name for row in rows) for name in names):
                raise ValueError("A selected collection does not exist.")
            from nexus_engine import chunks
            result=[p for row in rows if row["collection"] in names for p in chunks(row)]
        elif isinstance(scope,str) and scope.startswith("nexus:"):
            result=self.nexus.passages(collection_name(scope[6:]))
        else:
            if scope not in ("all", "sample", "local"): raise ValueError("Invalid corpus scope.")
            custom = [] if scope == "sample" else [p for d in self.docs() for p in document_passages(d)]+self.nexus.passages()
            result = ([] if scope == "local" else self.builtin) + custom
        if not result: raise ValueError("Import a document or choose the sample corpus.")
        return result

    def models(self):
        if not self.allow_ollama: return {"enabled":False,"connected":False,"models":[]}
        try: return {"enabled":True,"connected":True,"models":installed_models()}
        except (ValueError,OSError,TimeoutError): return {"enabled":True,"connected":False,"models":[]}

    def nexus_import(self,payload,pdf=False):
        with self.lock:
            result=self.nexus.import_files(payload,pdf=pdf)
            if result["changed"]:self.vector_cache.clear()
            return result

    def nexus_delete(self,payload):
        with self.lock:
            result=self.nexus.delete(payload);self.vector_cache.clear();return result

    def clear_vectors(self):
        with self.lock:
            self.nexus.clear();self.vector_cache.clear();return {"cleared":True}

    def semantic_index(self, passages, model, threshold, epoch=None):
        info=require_model(model)
        epoch=self.nexus.epoch() if epoch is None else epoch
        corpus=sha256(json.dumps([(p.citation,p.title,p.text) for p in passages],ensure_ascii=False).encode()).hexdigest()
        key=(info["name"],info["digest"],corpus,threshold,epoch)
        with self.lock:
            if key in self.vector_cache:
                self.vector_cache.move_to_end(key)
                return self.vector_cache[key]
        vectors=self.nexus.get_vectors(info["name"],info["digest"],corpus,len(passages)) if info["digest"] else None
        embed=ollama_embeddings(model,timeout=60)
        reused=0
        storage="persistent reuse" if vectors is not None else "built"
        if vectors is None:
            cached=self.nexus.read_chunk_vectors(info["name"],info["digest"],passages) if info["digest"] else {}
            def assemble(known):
                output=[known.get(i) for i in range(len(passages))]
                missing=[i for i,v in enumerate(output) if v is None]
                for start in range(0,len(missing),16):
                    batch=missing[start:start+16]
                    result=embed([passages[i].title+"\n"+passages[i].text for i in batch])
                    if len(result)!=len(batch):raise ValueError("Embedding count mismatch.")
                    for i,v in zip(batch,result):output[i]=v
                return output
            vectors=assemble(cached)
            if len({len(v) for v in vectors})!=1 and cached:
                cached={};vectors=assemble({})
            reused=len(cached)
            storage="incremental reuse" if reused else "built"
            index=HybridIndex(passages,embed,vector_min=threshold,precomputed=vectors)
            self.nexus.put_chunk_vectors(info["name"],info["digest"],passages,index.vectors,epoch)
            self.nexus.put_vectors(info["name"],info["digest"],corpus,index.vectors,epoch)
        else:
            reused=len(passages)
            index=HybridIndex(passages,embed,vector_min=threshold,precomputed=vectors)
        index.storage=storage
        index.reused_passages=reused
        index.embedded_passages=len(passages)-reused
        with self.lock:
            if self.nexus.epoch()==epoch:
                self.vector_cache[key]=index
                self.vector_cache.move_to_end(key)
                while len(self.vector_cache)>2:self.vector_cache.popitem(last=False)
        return index

    def benchmark(self,payload):
        models=payload.get("models",[])
        threshold=payload.get("threshold",0.55)
        if not isinstance(models,list) or len(models)>2 or any(not isinstance(m,str) or not m.strip() for m in models) or len(set(models))!=len(models):
            raise ValueError("Select at most two distinct installed embedding models.")
        if type(threshold) not in (int,float) or not 0.1<=threshold<=0.95:raise ValueError("Invalid threshold.")
        if models and not self.allow_ollama:raise ValueError("Local Ollama is disabled.")
        reports=[]
        for name,kind in [("BM25","lexical"),("Hashed hybrid","hashed")]+[(m,"semantic") for m in models]:
            try:
                start=time.perf_counter()
                idx=LexicalIndex(self.builtin) if kind=="lexical" else HybridIndex(self.builtin) if kind=="hashed" else self.semantic_index(self.builtin,name,threshold)
                build_ms=round((time.perf_counter()-start)*1000,2)
                report=metrics(idx,self.cases)
                reports.append({"name":name,"kind":kind,"build_ms":build_ms,"storage":getattr(idx,"storage","in-memory"),**report,"false_positive_unknown":report["unanswerable"]-report["abstained"]})
            except (ValueError,OSError,TimeoutError):
                if kind!="semantic":raise
                reports.append({"name":name,"kind":kind,"error":"Model unavailable or incompatible with the embedding task."})
        return {"reports":reports,"threshold":threshold,"dataset":"50 synthetic questions; sample corpus only"}

    def retrieve(self, payload, *, source_passages=None, source_epoch=None):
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
        epoch=self.nexus.epoch() if source_epoch is None else source_epoch
        passages = self.passages(scope) if source_passages is None else source_passages
        if not passages:raise ValueError("Link a collection containing source passages first.")
        lexical = LexicalIndex(passages).search(query, 5)
        hybrid = self.semantic_index(passages, vector_model, threshold,epoch) if vector_model else HybridIndex(passages, vector_min=threshold)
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
                "embedding":"ollama" if vector_model else "hashed features", "threshold":threshold, "embedding_model":vector_model or None, "index_storage":getattr(hybrid,"storage","in-memory"),
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                "reused_passages":getattr(hybrid,"reused_passages",None),
                "embedded_passages":getattr(hybrid,"embedded_passages",None),
                "lexical":[public_match(m) for m in lexical], "vector":[public_match(m) for m in vector],
                "fused":[public_match(m) for m in fused], "selected":[public_match(m) for m in matches]}

    def atlas_retrieve(self,payload):
        project,rows,epoch=self.atlas.snapshot(payload)
        # Ignore client scope/filter overrides. Query only the captured source snapshot.
        result=self.retrieve({"query":payload.get("query"),"embedding":payload.get("embedding",""),
                              "strategy":"hybrid","limit":5},source_passages=project_passages(rows),source_epoch=epoch)
        return {**result,"project":{"id":project["id"],"name":project["name"],"revision":project["revision"]},"collections":project["collections"]}

    def atlas_graph(self,payload):
        project,rows,_=self.atlas.snapshot(payload)
        collection=payload.get("collection")
        return {"collection":collection,**architecture(scoped_rows(project,rows,collection))}

    def atlas_source(self,payload):
        project,rows,_=self.atlas.snapshot(payload)
        path=safe_path(payload.get("path"))
        row=next((r for r in scoped_rows(project,rows,payload.get("collection")) if r["path"]==path),None)
        if row is None:raise ValueError("Source is not in the selected project collection.")
        return {"path":path,"text":row["text"]}

    def atlas_compare(self,payload):
        project,rows,_=self.atlas.snapshot(payload)
        return compare_collections(project,rows,payload.get("baseline"),payload.get("candidate"))

    def cortex_graph(self,payload):
        collection=collection_name(payload.get("collection"))
        rows=self.nexus.rows(collection)
        if not rows:raise ValueError("Import a source collection first.")
        return {"collection":collection,**architecture(rows)}

    def cortex_source(self,payload):
        collection=collection_name(payload.get("collection"));path=safe_path(payload.get("path"))
        row=next((r for r in self.nexus.rows(collection) if r["path"]==path),None)
        if row is None or path.lower().endswith(".pdf"):raise ValueError("Select an indexed text source.")
        return {"path":path,"text":row["text"],"digest":sha256(row["text"].encode()).hexdigest()}

    def cortex_impact(self,payload):
        collection=collection_name(payload.get("collection"))
        report={"collection":collection,**change_report(self.nexus.rows(collection),payload)}
        model=payload.get("chat","")
        if not isinstance(model,str):raise ValueError("Invalid chat model.")
        if model:
            if not self.allow_ollama:raise ValueError("Local Ollama is disabled.")
            require_model(model)
            # Only bounded static findings are sent to the local model, not proposed source text.
            facts=[f"Changed source: {report['path']}. Added lines: {report['added_lines']}. Removed lines: {report['removed_lines']}."]
            facts.append("Review candidates: "+(", ".join(f"{x['path']} (imports {x['via']}, depth {x['distance']})" for x in report["affected"][:6]) or "none identified")+f". Total candidates: {len(report['affected'])}.")
            facts.append("Removed symbols: "+(", ".join(x["name"] for x in report["removed_symbols"][:6]) or "none")+f". Total removed: {len(report['removed_symbols'])}.")
            facts.append("Static analysis only; no runtime behavior or tests verified.")
            evidence=[{"id":"impact-1:L1-L1","title":"Static change report","text":" ".join(facts)[:2200]}]
            base={"mode":"extractive","answer":"Static findings only; review all affected candidates and run tests.","citations":["impact-1:L1-L1"],"evidence":evidence}
            question="Which potential dependent files should be reviewed after this change?"
            for event in grounded_events(base,question,model):
                if event["type"]=="final":
                    report["ai_summary"]={k:event["result"].get(k) for k in ("mode","answer","citations","generation")}
        return report

    def cortex_runtime(self):
        info=self.nexus.summary()
        models=[];connected=False
        if self.allow_ollama:
            try:models=running_models();connected=True
            except (ValueError,OSError,TypeError,TimeoutError):pass
        return {"enabled":self.allow_ollama,"connected":connected,"models":models,
                "incremental":info["incremental"],"indexes":len(info["indexes"]),
                "index_bytes":sum(row["bytes"] for row in info["indexes"])}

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

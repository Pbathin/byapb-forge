"""Bounded local source intelligence and persistent vector cache. Never executes source."""
from __future__ import annotations
import ast
import base64
from hashlib import sha256
import json
import math
import posixpath
import re
import sqlite3
import struct
import subprocess
import sys
import time
import uuid
from pathlib import Path, PurePosixPath
from forge_rag import Passage
from forge_vectors import normalize

MAX_FILES=40
MAX_COLLECTIONS=8
MAX_FILE_CHARS=12000
MAX_BATCH=10
MAX_BATCH_CHARS=40000
MAX_CHUNKS=500
MAX_PDF_BYTES=500_000
MAX_CACHE_BYTES=24_000_000
MAX_CACHE_ENTRIES=6
MAX_CHUNK_CACHE_BYTES=12_000_000
MAX_CHUNK_CACHE_ENTRIES=1000
EXTENSIONS={".py",".js",".jsx",".mjs",".ts",".tsx",".java",".go",".rs",".cs",".css",".html",".sql",".md",".txt",".json",".yaml",".yml",".pdf"}
BLOCKED={"node_modules","dist","build","vendor","coverage","target","__pycache__","venv","secrets","credentials","private","keys"}
SECRET_NAME=re.compile(r"(^|[._-])(secret|secrets|credentials|password|passwd|private[-_]?key|token|apikey)([._-]|$)",re.I)
# Heuristic only; never include matching source or secret values in errors.
SECRET_TEXT=re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:gh[pousr]_[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{16}|sk-[A-Za-z0-9_-]{24,})\b|\b(?:password|api[_-]?key|client[_-]?secret|access[_-]?token)\s*[:=]\s*[\"'][^\"'\n]{10,}[\"']",re.I)

def collection_name(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,47}",value):
        raise ValueError("Collection must be 1–48 letters, numbers, spaces, hyphens or underscores.")
    return value

def safe_path(path):
    if not isinstance(path,str) or not 1<=len(path)<=160 or "\\" in path or ":" in path or path.startswith("/") or any(ord(x)<32 for x in path):
        raise ValueError("Use a bounded relative source path.")
    parts=path.split("/")
    if any(not p or p.startswith(".") or p.lower() in BLOCKED or SECRET_NAME.search(p) for p in parts):
        raise ValueError("Hidden, generated, credential-like or excluded paths are refused.")
    if PurePosixPath(path).suffix.lower() not in EXTENSIONS:
        raise ValueError("Unsupported source file type.")
    return path

def safe_text(value):
    if not isinstance(value,str) or not value.strip() or len(value)>MAX_FILE_CHARS or any(ord(ch)<32 and ch not in "\n\r\t" for ch in value):
        raise ValueError("Source must be nonempty bounded plain text (12,000 characters).")
    if any(len(line)>800 for line in value.splitlines()):
        raise ValueError("Source has a line longer than 800 characters.")
    if SECRET_TEXT.search(value):raise ValueError("Source resembles a credential or private key; import refused.")
    return value.replace("\r\n","\n").replace("\r","\n")

def extract_pdf(encoded):
    if not isinstance(encoded,str) or len(encoded)>700_000:raise ValueError("PDF exceeds the 500 KB limit.")
    try: raw=base64.b64decode(encoded,validate=True)
    except (ValueError,TypeError):raise ValueError("Invalid PDF encoding.") from None
    if len(raw)>MAX_PDF_BYTES or not raw.startswith(b"%PDF-"):raise ValueError("Upload a valid PDF up to 500 KB.")
    # Fixed worker, no user-controlled executable/path/arguments. Timeout and POSIX memory cap.
    try:
        out=subprocess.run([sys.executable,"-I",str(Path(__file__).with_name("nexus_pdf.py"))],input=raw,capture_output=True,timeout=12,check=False)
    except subprocess.TimeoutExpired:raise ValueError("PDF extraction exceeded the local time limit.") from None
    if out.returncode or len(out.stdout)>80_000:raise ValueError("PDF extraction failed or exceeded limits; install optional pypdf and use a trusted text PDF.")
    try: data=json.loads(out.stdout)
    except (ValueError,UnicodeError):raise ValueError("Invalid PDF extraction result.") from None
    if not isinstance(data,dict) or not isinstance(data.get("text"),str):raise ValueError("PDF contains no supported text.")
    return safe_text(data["text"])

def inspect_source(path,source):
    """Python AST, Markdown headings, best-effort JS/TS and other source declarations."""
    suffix=PurePosixPath(path).suffix.lower()
    symbols=[];imports=[];parser="text"
    if suffix==".py":
        try:
            tree=ast.parse(source);parser="python-ast"
            for node in ast.walk(tree):
                if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                    symbols.append({"name":node.name,"kind":"class" if isinstance(node,ast.ClassDef) else "function","line":node.lineno})
                elif isinstance(node,ast.Import):
                    imports.extend({"target":a.name,"line":node.lineno,"kind":"python"} for a in node.names)
                elif isinstance(node,ast.ImportFrom):
                    target="."*node.level+(node.module or "")
                    if node.module: imports.append({"target":target,"line":node.lineno,"kind":"python"})
                    else: imports.extend({"target":target+a.name,"line":node.lineno,"kind":"python"} for a in node.names)
        except (SyntaxError,ValueError,RecursionError):parser="python-text-fallback"
    elif suffix in {".js",".jsx",".mjs",".ts",".tsx"}:
        parser="js-ts-heuristic"
        for number,line in enumerate(source.splitlines(),1):
            match=re.match(r"\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(function|class|interface|type|const|let)\s+([A-Za-z_$][\w$]*)",line)
            if match:symbols.append({"name":match[2],"kind":match[1],"line":number})
        # Static import/export only; intentional heuristic (not a parser).
        pattern=r"""(?m)^\s*(?:import\s+(?:[^;\n]*?\s+from\s+)?|export\s+[^;\n]*?\s+from\s+)["']([^"'\n]+)["']"""
        for m in re.finditer(pattern,source):imports.append({"target":m[1],"line":source.count("\n",0,m.start())+1,"kind":"js"})
    elif suffix==".md":
        parser="markdown-headings"
        symbols=[{"name":m[1][:100],"kind":"heading","line":i} for i,line in enumerate(source.splitlines(),1) if (m:=re.match(r"^#{1,6}\s+(.+)",line))]
    elif suffix==".pdf":
        parser="pdf-extracted-text"
        symbols=[{"name":line[2:],"kind":"page","line":i} for i,line in enumerate(source.splitlines(),1) if re.fullmatch(r"# Page \d+",line)]
    else:
        parser="line-text"
    return {"parser":parser,"symbols":sorted(symbols,key=lambda s:(s["line"],s["name"]))[:100],"imports":imports[:100]}

def chunks(row):
    lines=row["text"].splitlines()
    analysis=inspect_source(row["path"],row["text"])
    markers={s["line"]-1:s["name"] for s in analysis["symbols"]}
    result=[];start=0;section="";index=0
    while start<len(lines):
        if start in markers:section=markers[start]
        end=start;size=0
        while end<len(lines) and end-start<12:
            if end>start and end in markers:break
            if end>start and size+len(lines[end])+1>1200:break
            size+=len(lines[end])+1;end+=1
        content="\n".join(lines[start:end])
        if content.strip():
            title=(row["path"]+(" · "+section if section else ""))[:160]
            result.append(Passage(row["id"],title,start+1,end,content))
        start=end
    return result

def dependency_edges(rows):
    paths={r["path"]:r for r in rows};edges=[];unresolved=[]
    for row in rows:
        for item in inspect_source(row["path"],row["text"])["imports"]:
            target=item["target"];candidates=[]
            parent=posixpath.dirname(row["path"])
            if item["kind"]=="js" and target.startswith("."):
                base=posixpath.normpath(posixpath.join(parent,target))
                candidates=[base]+[base+e for e in (".js",".jsx",".mjs",".ts",".tsx")]+[base+"/index"+e for e in (".js",".ts",".tsx")]
            elif item["kind"]=="python":
                level=len(target)-len(target.lstrip("."))
                name=target.lstrip(".").replace(".","/")
                base=parent if level else ""
                for _ in range(max(0,level-1)):base=posixpath.dirname(base)
                base=posixpath.normpath(posixpath.join(base,name))
                candidates=[base+".py",base+"/__init__.py"]
                # Folder-selection preserves the top-level directory prefix.
                if not level and "/" in row["path"]:
                    root=row["path"].split("/")[0]
                    candidates += [root+"/"+c for c in candidates.copy()]
            found=next((p for p in candidates if p in paths and p!=row["path"]),None)
            if found:edges.append({"from":row["path"],"to":found,"line":item["line"]})
            else:unresolved.append({"from":row["path"],"target":target,"line":item["line"]})
    return edges[:300],unresolved[:300]

class ClosingConnection(sqlite3.Connection):
    """Commit/roll back like SQLite's standard context, then release the handle.

    sqlite3.Connection's context manager normally leaves the connection open.
    Explicit closure matters for Windows file locks and bounded local resources.
    All Forge stores use one transaction context per connection.
    """
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


class NexusStore:
    def __init__(self, db_path):
        self.path=str(db_path)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS nexus_files (id TEXT PRIMARY KEY, collection TEXT NOT NULL, path TEXT NOT NULL, text TEXT NOT NULL, UNIQUE(collection,path))")
            db.execute("CREATE TABLE IF NOT EXISTS vector_indexes (cache_key TEXT PRIMARY KEY, model TEXT NOT NULL, digest TEXT NOT NULL, corpus TEXT NOT NULL, dims INTEGER NOT NULL, count INTEGER NOT NULL, vectors BLOB NOT NULL, touched REAL NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS nexus_meta (id INTEGER PRIMARY KEY CHECK(id=1), epoch INTEGER NOT NULL)")
            db.execute("INSERT OR IGNORE INTO nexus_meta VALUES (1,0)")
            db.execute("CREATE TABLE IF NOT EXISTS cortex_vectors (cache_key TEXT PRIMARY KEY, source_id TEXT NOT NULL, dims INTEGER NOT NULL, vector BLOB NOT NULL, touched REAL NOT NULL)")
    def connect(self):return sqlite3.connect(self.path,timeout=5,factory=ClosingConnection)
    @staticmethod
    def invalidate(db, changed_sources=None):
        db.execute("DELETE FROM vector_indexes")
        if changed_sources is None:
            db.execute("DELETE FROM cortex_vectors")
        else:
            db.executemany("DELETE FROM cortex_vectors WHERE source_id=?", [(sid,) for sid in changed_sources])
        db.execute("UPDATE nexus_meta SET epoch=epoch+1 WHERE id=1")
    def clear(self):
        with self.connect() as db:self.invalidate(db)
    def epoch(self):
        with self.connect() as db:return db.execute("SELECT epoch FROM nexus_meta WHERE id=1").fetchone()[0]
    def rows(self,collection=None):
        with self.connect() as db:
            records=db.execute("SELECT id,collection,path,text FROM nexus_files"+(" WHERE collection=?" if collection is not None else "")+" ORDER BY collection,path",(() if collection is None else (collection,))).fetchall()
        return [dict(zip(("id","collection","path","text"),r)) for r in records]
    def import_files(self, payload, pdf=False):
        collection=collection_name(payload.get("collection"))
        files=payload.get("files")
        if not isinstance(files,list) or not 1<=len(files)<=MAX_BATCH:raise ValueError("Select 1–10 files per import.")
        prepared=[];seen=set()
        for file in files:
            if not isinstance(file,dict):raise ValueError("Invalid file entry.")
            path=safe_path(file.get("path"))
            if path in seen:raise ValueError("Duplicate path in import.")
            seen.add(path)
            if PurePosixPath(path).suffix.lower()==".pdf":
                if not pdf or len(files)!=1:raise ValueError("Import one PDF separately.")
                content=extract_pdf(file.get("pdf"))
            else:
                if pdf:raise ValueError("PDF endpoint only accepts PDFs.")
                content=safe_text(file.get("text"))
            row={"id":"nexus-"+uuid.uuid4().hex,"collection":collection,"path":path,"text":content}
            if len(chunks(row))>100:raise ValueError("File exceeds 100 chunks.")
            prepared.append(row)
        if sum(len(r["text"]) for r in prepared)>MAX_BATCH_CHARS:raise ValueError("Batch exceeds 40,000 text characters.")
        # Atomic validation and upsert, with preserved source IDs for replaced paths.
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing=[dict(zip(("id","collection","path","text"),r)) for r in db.execute("SELECT id,collection,path,text FROM nexus_files")]
            merged={(r["collection"],r["path"]):r for r in existing}
            changed=[];created=0
            for row in prepared:
                key=(collection,row["path"])
                if key in merged:
                    row["id"]=merged[key]["id"]
                    if row["text"]!=merged[key]["text"]:changed.append(row)
                else:
                    created+=1;changed.append(row)
                merged[key]=row
            if len(merged)>MAX_FILES or len({k[0] for k in merged})>MAX_COLLECTIONS:raise ValueError("Nexus storage limit: 40 files and 8 collections.")
            if sum(len(chunks(r)) for r in merged.values())>MAX_CHUNKS:raise ValueError("Nexus storage limit: 500 source chunks.")
            db.executemany("INSERT INTO nexus_files VALUES (?,?,?,?) ON CONFLICT(collection,path) DO UPDATE SET text=excluded.text",[(r["id"],r["collection"],r["path"],r["text"]) for r in changed])
            if changed:self.invalidate(db,[r["id"] for r in changed])
        return {"changed":len(changed),"created":created,"unchanged":len(prepared)-len(changed),"imported":len(prepared),"collection":collection,"files":[{"id":r["id"],"path":r["path"],"chunks":len(chunks(r))} for r in prepared]}
    def delete(self,payload):
        file_id=payload.get("id")
        if not isinstance(file_id,str) or not re.fullmatch(r"nexus-[a-f0-9]{32}",file_id):raise ValueError("Invalid source ID.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT collection FROM nexus_files WHERE id=?",(file_id,)).fetchone()
            if row is None:raise ValueError("Source not found.")
            db.execute("DELETE FROM nexus_files WHERE id=?",(file_id,))
            # Last-source deletion must detach Atlas links atomically. Reusing
            # the same collection name later must not silently re-link data.
            if not db.execute("SELECT 1 FROM nexus_files WHERE collection=? LIMIT 1",(row[0],)).fetchone() and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='atlas_members'").fetchone():
                db.execute("UPDATE atlas_projects SET revision=revision+1 WHERE id IN (SELECT project_id FROM atlas_members WHERE collection=?)",(row[0],))
                db.execute("DELETE FROM atlas_members WHERE collection=?",(row[0],))
            self.invalidate(db,[file_id])
        return {"deleted":True}
    def summary(self):
        rows=self.rows();files=[]
        for r in rows:
            details=inspect_source(r["path"],r["text"])
            files.append({k:r[k] for k in ("id","collection","path")} | {"lines":len(r["text"].splitlines()),"chunks":len(chunks(r)),**details})
        with self.connect() as db:
            indexes=[dict(zip(("model","dimensions","chunks","bytes"),r)) for r in db.execute("SELECT model,dims,count,length(vectors) FROM vector_indexes ORDER BY touched DESC")]
            chunk_count,chunk_bytes=db.execute("SELECT count(*),coalesce(sum(length(vector)),0) FROM cortex_vectors").fetchone()
        return {"incremental":{"entries":chunk_count,"bytes":chunk_bytes,"limit_bytes":MAX_CHUNK_CACHE_BYTES},"files":files,"collections":sorted({r["collection"] for r in rows}),"indexes":indexes,"limits":{"files":MAX_FILES,"collections":MAX_COLLECTIONS,"chunks":MAX_CHUNKS}}
    def inspect(self,collection):
        rows=self.rows(collection_name(collection))
        edges,unresolved=dependency_edges(rows)
        return {"collection":collection,"files":[{**{k:r[k] for k in ("id","path")},"lines":len(r["text"].splitlines()),**inspect_source(r["path"],r["text"]),"chunks":[{"id":p.citation,"title":p.title,"text":p.text} for p in chunks(r)]} for r in rows],"edges":edges,"unresolved":unresolved}
    def passages(self,collection=None):
        return [p for row in self.rows(collection) for p in chunks(row)]
    @staticmethod
    def passage_key(model,digest,p):
        return sha256(json.dumps(["cortex-embed-v2",model,digest,p.source_id,p.title,p.text],ensure_ascii=False).encode()).hexdigest()
    def read_chunk_vectors(self,model,digest,passages):
        found={}
        with self.connect() as db:
            for i,p in enumerate(passages):
                if not p.source_id.startswith("nexus-"):continue
                key=self.passage_key(model,digest,p)
                row=db.execute("SELECT dims,vector FROM cortex_vectors WHERE cache_key=? AND source_id=?",(key,p.source_id)).fetchone()
                if row is None:continue
                dims,blob=row
                try:
                    if not 1<=dims<=4096 or len(blob)!=dims*8:raise ValueError()
                    v=struct.unpack("<"+"d"*dims,blob)
                    if not all(math.isfinite(x) for x in v) or abs(sum(x*x for x in v)-1)>1e-5:raise ValueError()
                except (ValueError,TypeError,struct.error):
                    db.execute("DELETE FROM cortex_vectors WHERE cache_key=?",(key,));continue
                found[i]=v
                db.execute("UPDATE cortex_vectors SET touched=? WHERE cache_key=?",(time.time(),key))
        return found
    def put_chunk_vectors(self,model,digest,passages,vectors,epoch):
        if not digest:return False
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT epoch FROM nexus_meta WHERE id=1").fetchone()[0]!=epoch:return False
            source_ids={r[0] for r in db.execute("SELECT id FROM nexus_files")}
            for p,v in zip(passages,vectors):
                if p.source_id not in source_ids:continue
                v=normalize(v);blob=struct.pack("<"+"d"*len(v),*v)
                db.execute("INSERT OR REPLACE INTO cortex_vectors VALUES (?,?,?,?,?)",(self.passage_key(model,digest,p),p.source_id,len(v),blob,time.time()))
            while True:
                count,size=db.execute("SELECT count(*),coalesce(sum(length(vector)),0) FROM cortex_vectors").fetchone()
                if count<=MAX_CHUNK_CACHE_ENTRIES and size<=MAX_CHUNK_CACHE_BYTES:break
                db.execute("DELETE FROM cortex_vectors WHERE cache_key=(SELECT cache_key FROM cortex_vectors ORDER BY touched,cache_key LIMIT 1)")
        return True
    @staticmethod
    def key(model,digest,corpus):
        return sha256(json.dumps(["forge-vector-v2",model,digest,corpus]).encode()).hexdigest()
    def get_vectors(self,model,digest,corpus,count):
        key=self.key(model,digest,corpus)
        with self.connect() as db:
            row=db.execute("SELECT dims,count,vectors FROM vector_indexes WHERE cache_key=?",(key,)).fetchone()
            if not row:return None
            dims,n,blob=row
            try:
                if not 1<=dims<=4096 or n!=count or len(blob)!=dims*n*8 or len(blob)>MAX_CACHE_BYTES:raise ValueError("Corrupt index.")
                raw=struct.unpack("<"+"d"*(dims*n),blob)
                vectors=[tuple(raw[i:i+dims]) for i in range(0,len(raw),dims)]
                if any(not all(math.isfinite(v) for v in vector) or abs(sum(v*v for v in vector)-1)>1e-5 for vector in vectors):raise ValueError("Corrupt vector.")
            except (ValueError,TypeError,struct.error):
                db.execute("DELETE FROM vector_indexes WHERE cache_key=?",(key,));return None
            db.execute("UPDATE vector_indexes SET touched=? WHERE cache_key=?",(time.time(),key))
            return vectors
    def put_vectors(self,model,digest,corpus,vectors,epoch):
        if not digest or not vectors:return False
        dims=len(vectors[0]);n=len(vectors)
        if not 1<=dims<=4096 or n*dims*8>MAX_CACHE_BYTES or any(len(v)!=dims for v in vectors):return False
        try:normalized=[normalize(v) for v in vectors]
        except ValueError:return False
        blob=struct.pack("<"+"d"*(dims*n),*(x for v in normalized for x in v))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT epoch FROM nexus_meta WHERE id=1").fetchone()[0]!=epoch:return False
            db.execute("INSERT OR REPLACE INTO vector_indexes VALUES (?,?,?,?,?,?,?,?)",(self.key(model,digest,corpus),model,digest,corpus,dims,n,blob,time.time()))
            while True:
                count,size=db.execute("SELECT count(*),coalesce(sum(length(vectors)),0) FROM vector_indexes").fetchone()
                if count<=MAX_CACHE_ENTRIES and size<=MAX_CACHE_BYTES:break
                db.execute("DELETE FROM vector_indexes WHERE cache_key=(SELECT cache_key FROM vector_indexes ORDER BY touched,cache_key LIMIT 1)")
        return True

"""Atlas project metadata, consistent source snapshots and bounded comparisons."""
from __future__ import annotations
from difflib import SequenceMatcher
from hashlib import sha256
import re
import sqlite3
import uuid
from cortex_engine import architecture, NOTICE
from nexus_engine import collection_name, inspect_source, chunks, SECRET_TEXT, ClosingConnection

MAX_PROJECTS=12
MAX_LINKS=3
PROJECT_RE=re.compile(r"atlas-[a-f0-9]{32}")

def project_id(value):
    if not isinstance(value,str) or not PROJECT_RE.fullmatch(value):
        raise ValueError("Invalid Atlas project ID.")
    return value

def metadata(value,label,limit,empty=False):
    if not isinstance(value,str) or len(value)>limit or any(ord(c)<32 for c in value) or (not empty and not value.strip()):
        raise ValueError(f"{label} must be bounded plain text (max {limit} characters).")
    value=value.strip()
    if SECRET_TEXT.search(value):raise ValueError("Project metadata resembles a credential; refused.")
    return value

def collection_links(value):
    if not isinstance(value,list) or len(value)>MAX_LINKS:
        raise ValueError("Link at most three existing collections.")
    names=[collection_name(x) for x in value]
    if len(set(names))!=len(names):raise ValueError("Collections must be distinct.")
    return sorted(names)

class AtlasStore:
    def __init__(self,path):
        self.path=str(path)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS atlas_projects (id TEXT PRIMARY KEY,name TEXT NOT NULL,description TEXT NOT NULL,archived INTEGER NOT NULL CHECK(archived IN (0,1)),revision INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS atlas_members (project_id TEXT NOT NULL REFERENCES atlas_projects(id) ON DELETE CASCADE,collection TEXT NOT NULL,PRIMARY KEY(project_id,collection))")
    def connect(self):
        db=sqlite3.connect(self.path,timeout=5,factory=ClosingConnection)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db
    @staticmethod
    def _project(db,id_):
        row=db.execute("SELECT * FROM atlas_projects WHERE id=?",(id_,)).fetchone()
        if row is None:raise ValueError("Atlas project not found.")
        p=dict(row);p["archived"]=bool(p["archived"])
        p["collections"]=[r[0] for r in db.execute("SELECT collection FROM atlas_members WHERE project_id=? ORDER BY collection",(id_,))]
        return p
    def list(self):
        with self.connect() as db:
            db.execute("BEGIN")
            available=[dict(r) for r in db.execute("SELECT collection AS name,count(*) AS files FROM nexus_files GROUP BY collection ORDER BY collection")]
            counts={r["name"]:r["files"] for r in available}
            projects=[]
            for row in db.execute("SELECT id FROM atlas_projects ORDER BY archived,name COLLATE NOCASE,id"):
                p=self._project(db,row[0]);p["files"]=sum(counts.get(n,0) for n in p["collections"]);projects.append(p)
        return {"projects":projects,"collections":available,"limits":{"projects":MAX_PROJECTS,"collections_per_project":MAX_LINKS}}

    def save(self,payload):
        name=metadata(payload.get("name"),"Project name",64)
        description=metadata(payload.get("description",""),"Description",240,empty=True)
        names=collection_links(payload.get("collections",[]))
        archived=payload.get("archived",False)
        if type(archived) is not bool:raise ValueError("Invalid archive state.")
        id_=payload.get("id")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            available={r[0] for r in db.execute("SELECT DISTINCT collection FROM nexus_files")}
            if not set(names)<=available:raise ValueError("A selected collection no longer exists.")
            if id_ is None:
                if archived or "revision" in payload:raise ValueError("New projects must be active.")
                if db.execute("SELECT count(*) FROM atlas_projects").fetchone()[0]>=MAX_PROJECTS:raise ValueError("Atlas project limit reached.")
                id_="atlas-"+uuid.uuid4().hex
                db.execute("INSERT INTO atlas_projects VALUES (?,?,?,?,1)",(id_,name,description,int(archived)))
            else:
                id_=project_id(id_);prior=self._project(db,id_)
                rev=payload.get("revision")
                if type(rev) is not int or rev!=prior["revision"]:raise ValueError("Project changed. Refresh before saving.")
                if prior["archived"] and archived:raise ValueError("Restore the project before editing.")
                db.execute("UPDATE atlas_projects SET name=?,description=?,archived=?,revision=revision+1 WHERE id=?",(name,description,int(archived),id_))
                db.execute("DELETE FROM atlas_members WHERE project_id=?",(id_,))
            db.executemany("INSERT INTO atlas_members VALUES (?,?)",[(id_,n) for n in names])
            return self._project(db,id_)

    def remove(self,payload):
        id_=project_id(payload.get("id"));rev=payload.get("revision")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            p=self._project(db,id_)
            if not p["archived"]:raise ValueError("Archive the project before removing metadata.")
            if type(rev) is not int or rev!=p["revision"]:raise ValueError("Project changed. Refresh before removing.")
            db.execute("DELETE FROM atlas_projects WHERE id=?",(id_,))
        return {"removed":True,"sources_retained":True}

    def snapshot(self,payload):
        id_=project_id(payload.get("id"))
        rev=payload.get("revision")
        if type(rev) is not int:raise ValueError("Project revision required.")
        with self.connect() as db:
            db.execute("BEGIN")
            p=self._project(db,id_)
            if rev!=p["revision"]:raise ValueError("Project changed. Refresh before continuing.")
            if p["archived"]:raise ValueError("Restore the archived project before analysis.")
            rows=[dict(r) for r in db.execute("SELECT f.id,f.collection,f.path,f.text FROM nexus_files f JOIN atlas_members m ON f.collection=m.collection WHERE m.project_id=? ORDER BY f.collection,f.path",(id_,))]
            epoch=db.execute("SELECT epoch FROM nexus_meta WHERE id=1").fetchone()[0]
        return p,rows,epoch

def scoped_rows(p,rows,collection):
    name=collection_name(collection)
    if name not in p["collections"]:raise ValueError("Collection is outside the selected project.")
    data=[r for r in rows if r["collection"]==name]
    if not data:raise ValueError("Collection is empty or no longer available.")
    return data

def project_passages(rows):
    # Existing citation IDs are stable; identical paths from different collections
    # are labeled so an engineering reviewer can distinguish their origins.
    from forge_rag import Passage
    return [Passage(p.source_id,(row["collection"]+" / "+p.title)[:220],p.start_line,p.end_line,p.text)
            for row in rows for p in chunks(row)]

def compare_collections(p,rows,baseline,candidate):
    if baseline==candidate:raise ValueError("Choose two distinct project collections.")
    a,b=scoped_rows(p,rows,baseline),scoped_rows(p,rows,candidate)
    left={r["path"]:r for r in a};right={r["path"]:r for r in b}
    result=[]
    counts={k:0 for k in ("added","removed","changed","unchanged")}
    for path in sorted(left.keys()|right.keys()):
        x,y=left.get(path),right.get(path)
        kind="added" if x is None else "removed" if y is None else "unchanged" if x["text"]==y["text"] else "changed"
        counts[kind]+=1
        if kind=="unchanged":continue
        before=x["text"] if x else "";after=y["text"] if y else ""
        # autojunk guards worst-case repeated-line matching; ranges are approximate.
        edits=SequenceMatcher(None,before.splitlines(),after.splitlines(),autojunk=True).get_opcodes()
        plus=sum(j2-j1 for tag,i1,i2,j1,j2 in edits if tag in ("insert","replace"))
        minus=sum(i2-i1 for tag,i1,i2,j1,j2 in edits if tag in ("delete","replace"))
        symbols=lambda s:{(z["kind"],z["name"]) for z in inspect_source(path,s)["symbols"]} if s else set()
        old,new=symbols(before),symbols(after)
        result.append({"path":path,"kind":kind,"added_lines":plus,"removed_lines":minus,
                       "added_symbols":[{"kind":k,"name":n} for k,n in sorted(new-old)],
                       "removed_symbols":[{"kind":k,"name":n} for k,n in sorted(old-new)],
                       "before_digest":sha256(before.encode()).hexdigest() if x else None,
                       "after_digest":sha256(after.encode()).hexdigest() if y else None})
    ea,eb=architecture(a),architecture(b)
    x={(e["from"],e["to"]) for e in ea["edges"]};y={(e["from"],e["to"]) for e in eb["edges"]}
    fmt=lambda edges:[{"from":f,"to":t} for f,t in sorted(edges)]
    return {"project":{"id":p["id"],"name":p["name"],"revision":p["revision"]},"baseline":baseline,"candidate":candidate,
            "counts":counts,"files":result,"added_edges":fmt(y-x),"removed_edges":fmt(x-y),
            "unresolved_before":len(ea["unresolved"]),"unresolved_after":len(eb["unresolved"]),
            "notice":"Comparison uses current explicitly indexed text, not Git history or runtime behavior. Line alignment may be approximate. "+NOTICE}

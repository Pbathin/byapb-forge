"""Read-only impact analysis and bounded runtime metrics. No source execution."""
from collections import defaultdict, deque
from difflib import SequenceMatcher
from hashlib import sha256
import json
from urllib import request
from forge_rag import MODEL_RE, NoRedirect
from nexus_engine import collection_name, safe_path, safe_text, inspect_source, dependency_edges

NOTICE = "Static import reachability is a review candidate, not a prediction of runtime behavior. Dynamic imports, aliases and external consumers may be missed."

def scopes(value):
    if not isinstance(value,list) or not 1<=len(value)<=3:
        raise ValueError("Select one to three source collections.")
    names=[collection_name(x) for x in value]
    if len(set(names))!=len(names):raise ValueError("Collections must be distinct.")
    return names

def change_report(rows, payload):
    """Compare a proposed full replacement against the current indexed source."""
    path=safe_path(payload.get("path"))
    if path.lower().endswith(".pdf"):raise ValueError("Impact analysis requires a text source, not a PDF.")
    proposed=safe_text(payload.get("proposed"))
    old=next((r for r in rows if r["path"]==path),None)
    if old is None:raise ValueError("Source is not present in this collection.")
    before=old["text"]
    expected=payload.get("base_digest")
    digest=sha256(before.encode()).hexdigest()
    if expected!=digest:raise ValueError("Indexed source changed. Reload its baseline before comparing.")
    changes=SequenceMatcher(None,before.splitlines(),proposed.splitlines(),autojunk=False).get_opcodes()
    added=sum(j2-j1 for tag,_,_,j1,j2 in changes if tag in ("insert","replace"))
    removed=sum(i2-i1 for tag,i1,i2,_,_ in changes if tag in ("delete","replace"))
    a,b=inspect_source(path,before),inspect_source(path,proposed)
    left={(s["name"],s["kind"]) for s in a["symbols"]};right={(s["name"],s["kind"]) for s in b["symbols"]}
    prior,unresolved=dependency_edges(rows)
    later,after_unresolved=dependency_edges([{**r,"text":proposed} if r["path"]==path else r for r in rows])
    old_targets={e["to"] for e in prior if e["from"]==path}
    new_targets={e["to"] for e in later if e["from"]==path}
    reverse=defaultdict(set)
    for edge in prior+later:reverse[edge["to"]].add(edge["from"])
    queue=deque([(path,0)]);seen={path};affected=[]
    if before!=proposed:
        while queue:
            node,distance=queue.popleft()
            for dependent in sorted(reverse[node]):
                if dependent in seen:continue
                seen.add(dependent);queue.append((dependent,distance+1))
                affected.append({"path":dependent,"distance":distance+1,"via":node})
    # Bounded change ranges only; full proposed text is not retained.
    ranges=[{"kind":tag,"before_start":i1+1,"before_count":i2-i1,"after_start":j1+1,"after_count":j2-j1}
            for tag,i1,i2,j1,j2 in changes if tag!="equal"]
    return {"path":path,"base_digest":digest,"changed":before!=proposed,"added_lines":added,"removed_lines":removed,
            "added_symbols":[{"name":n,"kind":k} for n,k in sorted(right-left)],
            "removed_symbols":[{"name":n,"kind":k} for n,k in sorted(left-right)],
            "added_dependencies":sorted(new_targets-old_targets),"removed_dependencies":sorted(old_targets-new_targets),
            "affected":affected,"ranges":ranges[:100],"range_count":len(ranges),
            "unresolved_before":sum(e["from"]==path for e in unresolved),
            "unresolved_after":sum(e["from"]==path for e in after_unresolved),
            "parser_before":a["parser"],"parser_after":b["parser"],"notice":NOTICE}

def architecture(rows):
    edges,unresolved=dependency_edges(rows)
    nodes=[]
    for row in rows:
        path=row["path"]
        nodes.append({"path":path,"symbols":len(inspect_source(path,row["text"])["symbols"]),
                      "imports":len({e["to"] for e in edges if e["from"]==path}),
                      "consumers":len({e["from"] for e in edges if e["to"]==path})})
    return {"nodes":nodes,"edges":edges,"unresolved":unresolved,"notice":NOTICE}

def running_models():
    """Fixed loopback endpoint only, validated and bounded, no model control."""
    opener=request.build_opener(request.ProxyHandler({}),NoRedirect())
    with opener.open("http://127.0.0.1:11434/api/ps",timeout=3) as response:
        raw=response.read(256_001)
    if len(raw)>256_000:raise ValueError("Runtime response too large.")
    body=json.loads(raw)
    if not isinstance(body,dict) or not isinstance(body.get("models"),list):raise ValueError("Invalid runtime response.")
    result=[]
    for model in body["models"][:32]:
        if not isinstance(model,dict):continue
        name=model.get("name")
        if not isinstance(name,str) or not MODEL_RE.fullmatch(name) or "cloud" in name.lower():continue
        def number(key):
            x=model.get(key)
            return x if type(x) is int and 0<=x<=10**15 else None
        result.append({"name":name,"size":number("size"),"size_vram":number("size_vram"),"context_length":number("context_length")})
    return result

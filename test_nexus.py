"""Source intelligence, persistent vectors, PDF and local API tests."""
import base64
import importlib.util
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from nexus_engine import NexusStore,safe_path,safe_text,inspect_source,chunks,dependency_edges,extract_pdf
from forge_vectors import feature_embeddings
from studio_core import Studio
from studio_server import make_server

FILES=[{"path":"app/service.py","text":"from .policy import can_access\n\ndef get_record(actor, record):\n    if not can_access(actor, record):\n        raise PermissionError('tenant mismatch')\n    return record"},
       {"path":"app/policy.py","text":"def can_access(actor, record):\n    return actor['tenant'] == record['tenant']"},
       {"path":"README.md","text":"# Architecture\nThe service calls the policy.\n# Testing\nUse synthetic tenant identifiers."}]
def pdf_bytes():
    stream=b"BT /F1 14 Tf 72 720 Td (Cobalt penguin manual) Tj ET"
    objects=[b"<< /Type /Catalog /Pages 2 0 R >>",b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
             b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
             b"<< /Length "+str(len(stream)).encode()+b" >>\nstream\n"+stream+b"\nendstream"]
    out=b"%PDF-1.4\n";offsets=[0]
    for i,obj in enumerate(objects,1):
        offsets.append(len(out));out+=f"{i} 0 obj\n".encode()+obj+b"\nendobj\n"
    xref=len(out);out+=b"xref\n0 6\n0000000000 65535 f \n"+b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    return out+f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()

class SourceTests(unittest.TestCase):
    def test_safe_path_allowlist(self):
        self.assertEqual(safe_path("app/utils.ts"),"app/utils.ts")
        for path in ("../file.py","/root/file.py","C:/a.py","a\\b.py",".git/config.txt","a/node_modules/lib.js","a/.env.txt","keys/private.py","credentials.json","a.exe","a//b.py","a\x00.py"):
            with self.subTest(path=path),self.assertRaises(ValueError):safe_path(path)
    def test_text_limits_and_secrets(self):
        for content in ("","x"*12001,"x"*801,"hello\x00world","api_key = 'synthetic_verylongsecret'","-----BEGIN PRIVATE KEY-----"):
            with self.assertRaises(ValueError):safe_text(content)
        self.assertEqual(safe_text(" a\r\nb ")," a\nb ")
    def test_python_ast(self):
        r=inspect_source("app/service.py",FILES[0]["text"])
        self.assertEqual(r["parser"],"python-ast");self.assertEqual(r["imports"][0]["target"],".policy")
        self.assertEqual(r["symbols"][0]["name"],"get_record");self.assertEqual(r["symbols"][0]["line"],3)
    def test_no_code_execution(self):
        r=inspect_source("x.py","raise RuntimeError('never executed')\ndef foo(): pass")
        self.assertEqual(r["symbols"][0]["name"],"foo")
    def test_python_parse_fallback(self):
        self.assertEqual(inspect_source("broken.py","def missing(")["parser"],"python-text-fallback")
    def test_js_heuristic(self):
        s=inspect_source("src/main.ts",'import { run } from "./util";\nexport function main() { run(); }')
        self.assertEqual(s["imports"][0]["target"],"./util");self.assertEqual(s["symbols"][0]["name"],"main")
    def test_markdown_chunks(self):
        row={"id":"nexus-"+'0'*32,"path":"README.md","text":FILES[2]["text"]}
        p=chunks(row);self.assertEqual(len(p),2);self.assertEqual((p[1].start_line,p[1].end_line),(3,4))
        self.assertIn("Testing",p[1].title)
    def test_chunk_original_ranges(self):
        row={"id":"nexus-"+'a'*32,"path":"app/service.py","text":FILES[0]["text"]}
        lines=row["text"].splitlines()
        for p in chunks(row):self.assertEqual(p.text,"\n".join(lines[p.start_line-1:p.end_line]))
    def test_resolved_dependency(self):
        edges,unknown=dependency_edges(FILES)
        self.assertEqual(edges,[{"from":"app/service.py","to":"app/policy.py","line":1}]);self.assertEqual(unknown,[])
    def test_js_resolve_and_unresolved(self):
        rows=[{"path":"src/main.ts","text":'import a from "./util";\nimport b from "external";'},{"path":"src/util.ts","text":"export const a=1;"}]
        edges,unknown=dependency_edges(rows)
        self.assertEqual(edges[0]["to"],"src/util.ts");self.assertEqual(unknown[0]["target"],"external")
    def test_bad_pdf(self):
        for bad in ("not base64!",base64.b64encode(b"not a pdf").decode()):
            with self.assertRaises(ValueError):extract_pdf(bad)
    @unittest.skipUnless(importlib.util.find_spec("pypdf"),"optional pypdf missing")
    def test_pdf_text(self):
        value=extract_pdf(base64.b64encode(pdf_bytes()).decode())
        self.assertIn("# Page 1",value);self.assertIn("Cobalt penguin manual",value)

class NexusPersistence(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"nexus.sqlite";self.s=Studio(self.path)
    def tearDown(self):self.tmp.cleanup()
    def import_sample(self,collection="sample"):
        return self.s.nexus_import({"collection":collection,"files":FILES})
    def test_batch_retrieval(self):
        self.assertEqual(self.import_sample()["imported"],3)
        r=self.s.retrieve({"query":"can_access tenant record","scope":"nexus:sample"})
        self.assertTrue(r["selected"]);self.assertIn("policy.py",r["selected"][0]["title"])
    def test_atomic_bad_file(self):
        with self.assertRaises(ValueError):self.s.nexus_import({"collection":"sample","files":[FILES[0],{"path":"../secrets.txt","text":"bad"}]})
        self.assertEqual(self.s.nexus.rows(),[])
    def test_duplicate_paths(self):
        with self.assertRaises(ValueError):self.s.nexus_import({"collection":"sample","files":[FILES[0],FILES[0]]})
    def test_collections_isolated(self):
        self.import_sample();self.s.nexus_import({"collection":"other","files":[{"path":"notes.md","text":"Purple dragon manual"}]})
        self.assertEqual(self.s.retrieve({"query":"Purple dragon","scope":"nexus:sample"})["mode"],"abstain")
        self.assertTrue(self.s.retrieve({"query":"Purple dragon","scope":"nexus:other"})["selected"])
    def test_replacement_stable_id(self):
        r=self.import_sample();old=r["files"][0]["id"]
        newer=self.s.nexus_import({"collection":"sample","files":[{"path":FILES[0]["path"],"text":"def replacement(): pass"}]})
        self.assertEqual(newer["files"][0]["id"],old)
        self.assertEqual(len(self.s.nexus.rows()),3)
        self.assertIn("replacement",next(f for f in self.s.nexus.inspect("sample")["files"] if f["id"]==old)["chunks"][0]["text"])
    def test_summary_and_restart(self):
        self.import_sample();again=Studio(self.path)
        summary=again.nexus.summary()
        self.assertEqual(summary["collections"],["sample"]);self.assertEqual(len(summary["files"]),3)
        self.assertEqual(len(again.nexus.inspect("sample")["edges"]),1)
    def test_delete_source(self):
        r=self.import_sample()
        self.s.nexus_delete({"id":r["files"][0]["id"]})
        self.assertEqual(len(self.s.nexus.rows()),2)
        self.assertEqual(self.s.nexus.inspect("sample")["edges"],[])
    def test_cache_reuse_after_restart(self):
        self.s.allow_ollama=True
        with patch("studio_core.require_model",return_value={"name":"test","digest":"abc"}),patch("studio_core.ollama_embeddings",return_value=feature_embeddings):
            a=self.s.semantic_index(self.s.builtin,"test",.55)
            self.assertEqual(a.storage,"built");self.assertEqual(len(self.s.nexus.summary()["indexes"]),1)
        calls=[]
        def embed(texts):calls.append(texts);return feature_embeddings(texts)
        again=Studio(self.path,True)
        with patch("studio_core.require_model",return_value={"name":"test","digest":"abc"}),patch("studio_core.ollama_embeddings",return_value=embed):
            b=again.semantic_index(again.builtin,"test",.55)
            self.assertEqual(b.storage,"persistent reuse");self.assertEqual(calls,[])
            b.search("retry transient errors");self.assertEqual(len(calls),1)
    def test_threshold_does_not_reembed_corpus(self):
        store=self.s.nexus;store.put_vectors("model","digest","corpus",[(1.0,0.0)],store.epoch())
        self.assertEqual(store.get_vectors("model","digest","corpus",1),[(1.0,0.0)])
        self.assertIsNone(store.get_vectors("model","different","corpus",1))
    def test_cache_corruption_removed(self):
        store=self.s.nexus;store.put_vectors("m","d","c",[(1.,0.)],store.epoch())
        with store.connect() as db:db.execute("UPDATE vector_indexes SET vectors=?",(b"bad",))
        self.assertIsNone(store.get_vectors("m","d","c",1));self.assertEqual(store.summary()["indexes"],[])
    def test_invalidate_mutations(self):
        store=self.s.nexus;epoch=store.epoch();store.put_vectors("m","d","c",[(1.,0.)],epoch)
        self.import_sample();self.assertEqual(store.summary()["indexes"],[])
        self.assertFalse(store.put_vectors("m","d","c",[(1.,0.)],epoch))
    def test_clear_retains_sources(self):
        self.import_sample();store=self.s.nexus;store.put_vectors("m","d","c",[(1.,0.)],store.epoch())
        self.s.clear_vectors();self.assertEqual(len(store.rows()),3);self.assertEqual(store.summary()["indexes"],[])
    def test_cache_size_bounded(self):
        store=self.s.nexus
        for i in range(8):store.put_vectors("m","d",str(i),[(1.,0.)],store.epoch())
        self.assertEqual(len(store.summary()["indexes"]),6)
    def test_benchmark_baselines(self):
        r=self.s.benchmark({})
        self.assertEqual([x["top1"] for x in r["reports"]],[32,33])
        self.assertTrue(all(x["p95_ms"]>=x["p50_ms"]>=0 for x in r["reports"]))
    def test_benchmark_refuses_duplicate_or_disabled_model(self):
        for p in ({"models":["x","x"]},{"models":["x"]},{"models":["x","y","z"]},{"threshold":True}):
            with self.assertRaises(ValueError):self.s.benchmark(p)
    @unittest.skipUnless(importlib.util.find_spec("pypdf"),"optional pypdf missing")
    def test_pdf_import_and_retrieval(self):
        self.s.nexus_import({"collection":"manual","files":[{"path":"manual.pdf","pdf":base64.b64encode(pdf_bytes()).decode()}]},pdf=True)
        r=self.s.retrieve({"query":"Cobalt penguin manual","scope":"nexus:manual"})
        self.assertIn("Page 1",r["selected"][0]["title"])

class NexusHTTP(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.server=make_server(0,Path(self.tmp.name)/"local.sqlite")
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.base=f"http://127.0.0.1:{self.server.server_address[1]}"
    def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()
    def post(self,path,payload,origin=None):
        request=Request(self.base+path,data=json.dumps(payload).encode(),headers={"Content-Type":"application/json","Origin":origin or self.base})
        return json.load(urlopen(request))
    def test_import_inspect_and_delete(self):
        r=self.post("/api/nexus/import",{"collection":"sample","files":FILES})
        status=json.load(urlopen(self.base+"/api/nexus/status"));self.assertEqual(len(status["files"]),3)
        self.assertEqual(len(self.post("/api/nexus/inspect",{"collection":"sample"})["edges"]),1)
        self.assertTrue(self.post("/api/nexus/delete",{"id":r["files"][0]["id"]})["deleted"])
    def test_cross_origin(self):
        with self.assertRaises(HTTPError) as cm:self.post("/api/nexus/import",{"collection":"sample","files":FILES},"https://evil.test")
        self.assertEqual(cm.exception.code,403)
    def test_path_policy_http(self):
        with self.assertRaises(HTTPError) as cm:self.post("/api/nexus/import",{"collection":"sample","files":[{"path":"../../x.py","text":"test"}]})
        self.assertEqual(cm.exception.code,400)
    def test_cortex_api(self):
        self.post("/api/nexus/import",{"collection":"sample","files":FILES})
        base=self.post("/api/cortex/source",{"collection":"sample","path":"app/policy.py"})
        r=self.post("/api/cortex/impact",{"collection":"sample","path":"app/policy.py","base_digest":base["digest"],"proposed":"def another(): pass"})
        self.assertEqual(r["affected"][0]["path"],"app/service.py")
        self.assertEqual(self.post("/api/cortex/graph",{"collection":"sample"})["nodes"][0]["path"],"README.md")
        self.assertFalse(json.load(urlopen(self.base+"/api/cortex/runtime"))["enabled"])
    def test_cortex_cross_origin(self):
        with self.assertRaises(HTTPError) as cm:self.post("/api/cortex/source",{"collection":"sample","path":"app/policy.py"},"https://evil.test")
        self.assertEqual(cm.exception.code,403)
    def test_atlas_api(self):
        self.post("/api/nexus/import",{"collection":"sample","files":FILES})
        self.post("/api/nexus/import",{"collection":"candidate","files":[{"path":"app/policy.py","text":"def another(): pass"}]})
        p=self.post("/api/atlas/save",{"name":"HTTP project","collections":["sample","candidate"]})
        ident={"id":p["id"],"revision":p["revision"]}
        self.assertEqual(len(json.load(urlopen(self.base+"/api/atlas"))["projects"]),1)
        self.assertEqual(len(self.post("/api/atlas/graph",{**ident,"collection":"sample"})["edges"]),1)
        self.assertIn("can_access",self.post("/api/atlas/source",{**ident,"collection":"sample","path":"app/policy.py"})["text"])
        r=self.post("/api/atlas/compare",{**ident,"baseline":"sample","candidate":"candidate"})
        self.assertEqual(r["counts"]["changed"],1)
        self.assertTrue(self.post("/api/atlas/retrieve",{**ident,"query":"tenant permission","scope":"sample"})["selected"])
    def test_atlas_cross_origin(self):
        with self.assertRaises(HTTPError) as cm:self.post("/api/atlas/save",{"name":"bad","collections":[]},"https://evil.test")
        self.assertEqual(cm.exception.code,403)
    def test_static_allowlist(self):
        with self.assertRaises(HTTPError) as cm:urlopen(self.base+"/nexus_engine.py")
        self.assertEqual(cm.exception.code,404)

class CortexTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.db=Path(self.tmp.name)/"cortex.sqlite";self.s=Studio(self.db)
        self.s.nexus_import({"collection":"architecture","files":FILES+[{"path":"app/entry.py","text":"from .service import get_record\ndef run(): return get_record(None, None)"}]})
        self.s.nexus_import({"collection":"manual","files":[{"path":"notes.md","text":"Cobalt penguin release manual. Tenant validation is mandatory."}]})
        self.s.nexus_import({"collection":"excluded","files":[{"path":"hidden-notes.md","text":"Violet dragon release token reference."}]})
    def tearDown(self):self.tmp.cleanup()
    def report(self,proposed):
        baseline=self.s.cortex_source({"collection":"architecture","path":"app/policy.py"})
        return self.s.cortex_impact({"collection":"architecture","path":"app/policy.py","base_digest":baseline["digest"],"proposed":proposed})
    def test_static_transitive_impact(self):
        r=self.report("def verify(actor, record): return False")
        self.assertEqual([x["path"] for x in r["affected"]],["app/service.py","app/entry.py"])
        self.assertEqual([x["distance"] for x in r["affected"]],[1,2])
        self.assertEqual([x["name"] for x in r["removed_symbols"]],["can_access"])
        self.assertEqual([x["name"] for x in r["added_symbols"]],["verify"])
        self.assertTrue(r["changed"]);self.assertNotIn("verify",self.s.cortex_source({"collection":"architecture","path":"app/policy.py"})["text"])
    def test_noop_report(self):
        self.assertFalse(self.report(FILES[1]["text"])["changed"])
        self.assertEqual(self.report(FILES[1]["text"])["affected"],[])
    def test_proposal_digest_conflict(self):
        with self.assertRaisesRegex(ValueError,"Indexed source changed"):
            self.s.cortex_impact({"collection":"architecture","path":"app/policy.py","base_digest":"stale","proposed":"def replacement(): pass"})
    def test_proposal_secret_rejected(self):
        with self.assertRaises(ValueError):self.report("password = 'not-a-real-password-1234'")
    def test_graph_nodes_and_edges(self):
        g=self.s.cortex_graph({"collection":"architecture"})
        self.assertEqual(len(g["nodes"]),4);self.assertEqual(len(g["edges"]),2)
        self.assertTrue(all(x["path"]!="notes.md" for x in g["nodes"]))
    def test_graph_unknown_collection(self):
        with self.assertRaises(ValueError):self.s.cortex_graph({"collection":"absent"})
    def test_multiscope_exact(self):
        r=self.s.retrieve({"query":"tenant validation mandatory cobalt penguin","scope":["architecture","manual"],"limit":5})
        titles=[x["title"] for x in r["selected"]]
        self.assertTrue(any("notes.md" in t for t in titles))
        ids={p.citation for p in self.s.passages(["architecture","manual"])}
        self.assertTrue(all(x["id"] in ids for x in r["selected"]))
    def test_scope_validation(self):
        for scope in ([],["architecture","architecture"],["architecture","manual","excluded","more"],["missing"],["../x"],[4]):
            with self.subTest(scope=scope):
                with self.assertRaises(ValueError):self.s.passages(scope)
    def test_multiscope_excludes_other_collections(self):
        self.assertEqual(self.s.retrieve({"query":"Violet dragon release token","scope":["architecture","manual"]})["mode"],"abstain")
    def test_stream_multiscope(self):
        events=list(self.s.chat_events({"query":"Cobalt penguin release manual","scope":["architecture","manual"],"history":[]}))
        self.assertEqual(events[-1]["type"],"final");self.assertIn("notes.md",events[-1]["result"]["selected"][0]["title"])
    def test_noop_reimport_preserves_epoch(self):
        epoch=self.s.nexus.epoch()
        r=self.s.nexus_import({"collection":"architecture","files":FILES})
        self.assertEqual((r["changed"],r["unchanged"],r["created"]),(0,3,0));self.assertEqual(self.s.nexus.epoch(),epoch)
    def test_incremental_reuse_after_update_and_restart(self):
        calls=[]
        def embed(texts):calls.extend(texts);return feature_embeddings(texts)
        self.s.allow_ollama=True
        with patch("studio_core.require_model",return_value={"name":"test","digest":"abc"}),patch("studio_core.ollama_embeddings",return_value=embed):
            passages=self.s.passages("nexus:architecture")
            initial=self.s.semantic_index(passages,"test",.55)
            self.assertEqual(initial.embedded_passages,len(passages))
            self.s.nexus_import({"collection":"architecture","files":[{"path":"app/policy.py","text":"def can_access(actor, record): return False"}]})
            again=Studio(self.db,True);calls.clear()
            p=again.passages("nexus:architecture");changed=again.semantic_index(p,"test",.55)
            self.assertEqual(changed.storage,"incremental reuse");self.assertGreater(changed.reused_passages,0)
            self.assertEqual(len(calls),changed.embedded_passages);self.assertLess(len(calls),len(p))
            self.assertTrue(all("policy.py" in x for x in calls))
    def test_retrieval_index_metrics(self):
        self.s.allow_ollama=True
        q={"query":"tenant validation","scope":"nexus:architecture","embedding":"test"}
        with patch("studio_core.require_model",return_value={"name":"test","digest":"abc"}),patch("studio_core.ollama_embeddings",return_value=feature_embeddings):
            first=self.s.retrieve(q)
            self.assertEqual(first["reused_passages"],0)
            self.assertEqual(first["embedded_passages"],first["corpus_size"])
            self.s.nexus_import({"collection":"architecture","files":[{"path":"app/policy.py","text":"def can_access(actor, record): return False"}]})
            again=Studio(self.db,True).retrieve(q)
            self.assertEqual(again["index_storage"],"incremental reuse")
            self.assertGreater(again["reused_passages"],0)
            self.assertGreater(again["embedded_passages"],0)
            self.assertEqual(again["reused_passages"]+again["embedded_passages"],again["corpus_size"])
        offline=self.s.retrieve({"query":"tenant validation","scope":"nexus:architecture"})
        self.assertIsNone(offline["reused_passages"]);self.assertIsNone(offline["embedded_passages"])
    def test_delete_erases_removed_source_vectors(self):
        self.s.allow_ollama=True
        with patch("studio_core.require_model",return_value={"name":"test","digest":"abc"}),patch("studio_core.ollama_embeddings",return_value=feature_embeddings):
            self.s.semantic_index(self.s.passages("nexus:architecture"),"test",.55)
        id_=next(r["id"] for r in self.s.nexus.rows("architecture") if r["path"]=="app/policy.py")
        self.s.nexus_delete({"id":id_})
        with self.s.nexus.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM cortex_vectors WHERE source_id=?",(id_,)).fetchone()[0],0)
        self.assertGreater(self.s.nexus.summary()["incremental"]["entries"],0)
        self.s.clear_vectors();self.assertEqual(self.s.nexus.summary()["incremental"]["entries"],0)
    def test_stale_vector_store_rejected(self):
        p=self.s.passages("nexus:architecture");epoch=self.s.nexus.epoch()
        self.s.clear_vectors()
        self.assertFalse(self.s.nexus.put_chunk_vectors("test","digest",p,feature_embeddings([x.text for x in p]),epoch))
    def test_corrupt_chunk_vector_removed(self):
        p=self.s.passages("nexus:architecture")
        self.s.nexus.put_chunk_vectors("test","digest",p,feature_embeddings([x.text for x in p]),self.s.nexus.epoch())
        with self.s.nexus.connect() as db:db.execute("UPDATE cortex_vectors SET vector=?",(b"bad",))
        self.assertEqual(self.s.nexus.read_chunk_vectors("test","digest",p),{})
    def test_disabled_monitor_does_not_contact_runtime(self):
        with patch("studio_core.running_models") as call:
            r=self.s.cortex_runtime();self.assertFalse(r["enabled"]);call.assert_not_called()
    def test_enabled_monitor(self):
        self.s.allow_ollama=True
        with patch("studio_core.running_models",return_value=[{"name":"test","size":123,"size_vram":0,"context_length":2048}]):
            r=self.s.cortex_runtime();self.assertTrue(r["connected"]);self.assertEqual(r["models"][0]["size"],123)
    def test_ai_impact_disabled(self):
        baseline=self.s.cortex_source({"collection":"architecture","path":"app/policy.py"})
        with self.assertRaisesRegex(ValueError,"disabled"):
            self.s.cortex_impact({"collection":"architecture","path":"app/policy.py","base_digest":baseline["digest"],"proposed":"def replacement(): pass","chat":"test"})
    def test_ai_impact_uses_bounded_findings_only(self):
        self.s.allow_ollama=True
        baseline=self.s.cortex_source({"collection":"architecture","path":"app/policy.py"})
        def events(result,question,model):
            self.assertNotIn("unique_marker_raw_proposed",json.dumps(result))
            yield {"type":"final","result":{**result,"mode":"generated","answer":"Review dependent sources."}}
        with patch("studio_core.require_model"),patch("studio_core.grounded_events",side_effect=events):
            report=self.s.cortex_impact({"collection":"architecture","path":"app/policy.py","base_digest":baseline["digest"],"proposed":"# unique_marker_raw_proposed\ndef replacement(): pass","chat":"test"})
            self.assertEqual(report["ai_summary"]["mode"],"generated")

class ConnectionLifecycleTests(unittest.TestCase):
    def test_stores_close_transactions_and_release_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"database with spaces.sqlite"
            studio=Studio(path)
            for store in (studio,studio.nexus,studio.atlas):
                with store.connect() as db:
                    self.assertEqual(db.execute("SELECT 1").fetchone()[0],1)
                with self.assertRaises(sqlite3.ProgrammingError):
                    db.execute("SELECT 1")
            # Keep Python references alive during deletion: Windows must release handles.
            path.unlink()
            self.assertFalse(path.exists())

    def test_rollback_and_close_on_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"rollback.sqlite"
            studio=Studio(path)
            with self.assertRaisesRegex(RuntimeError,"rollback"):
                with studio.connect() as db:
                    db.execute("INSERT INTO documents VALUES (?, ?, ?)",("id","test","test"))
                    raise RuntimeError("rollback")
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute("SELECT 1")
            self.assertEqual(studio.docs(),[])


class AtlasTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.db=Path(self.tmp.name)/"atlas.sqlite";self.s=Studio(self.db)
        self.s.nexus_import({"collection":"baseline","files":FILES})
        self.s.nexus_import({"collection":"candidate","files":[{"path":"app/service.py","text":FILES[0]["text"]},{"path":"app/policy.py","text":"def another(actor, record): return False"},{"path":"doc.md","text":"# Candidate\nReview altered policy."}]})
        self.s.nexus_import({"collection":"excluded","files":[{"path":"excluded-example.md","text":"Unique violet penguin astronomy guide."}]})
        self.p=self.s.atlas.save({"name":"Demo Project","description":"Synthetic reference","collections":["baseline","candidate"]})
    def tearDown(self):self.tmp.cleanup()
    def ident(self):return {"id":self.p["id"],"revision":self.p["revision"]}
    def test_project_persistence_and_counts(self):
        data=Studio(self.db).atlas.list();p=data["projects"][0]
        self.assertEqual(p["name"],"Demo Project");self.assertEqual(p["files"],6)
        self.assertEqual(p["collections"],["baseline","candidate"])
    def test_update_revision_stale_rejected(self):
        r=self.s.atlas.save({**self.p,"name":"Updated"})
        self.assertEqual(r["revision"],2)
        with self.assertRaisesRegex(ValueError,"Project changed"):self.s.atlas.save({**self.p,"name":"Stale"})
        self.assertEqual(self.s.atlas.list()["projects"][0]["name"],"Updated")
    def test_metadata_validation(self):
        for payload in ({"name":""},{"name":"x"*65},{"name":"valid","description":"bad\nline"},{"name":"valid","collections":["excluded","excluded"]},{"name":"valid","collections":["missing"]},{"name":"valid","collections":["baseline","candidate","excluded","missing"]},{"name":"valid","archived":True}):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):self.s.atlas.save(payload)
    def test_limit(self):
        for i in range(11):self.s.atlas.save({"name":f"Project {i}","collections":[]})
        with self.assertRaisesRegex(ValueError,"limit"):self.s.atlas.save({"name":"one more","collections":[]})
    def test_archive_blocks_analysis_and_restore(self):
        archived=self.s.atlas.save({**self.p,"archived":True})
        self.assertTrue(archived["archived"])
        with self.assertRaisesRegex(ValueError,"Restore"):
            self.s.atlas_retrieve({**archived,"query":"tenant"})
        restored=self.s.atlas.save({**archived,"archived":False})
        self.assertFalse(restored["archived"])
        self.assertTrue(self.s.atlas_retrieve({**restored,"query":"tenant"})["selected"])
    def test_archive_removal_only_metadata(self):
        with self.assertRaises(ValueError):self.s.atlas.remove(self.ident())
        archived=self.s.atlas.save({**self.p,"archived":True})
        self.assertTrue(self.s.atlas.remove(archived)["sources_retained"])
        self.assertEqual(self.s.atlas.list()["projects"],[])
        self.assertEqual(len(self.s.nexus.rows("baseline")),3)
    def test_scope_override_ignored(self):
        r=self.s.atlas_retrieve({**self.ident(),"query":"Unique violet penguin astronomy guide","scope":"nexus:excluded","chat":"unsafe-override"})
        self.assertEqual(r["mode"],"abstain")
        self.assertEqual(r["collections"],["baseline","candidate"])
    def test_scope_citations_and_origins(self):
        r=self.s.atlas_retrieve({**self.ident(),"query":"tenant validation policy"})
        self.assertTrue(r["selected"])
        allowed={x.citation for x in self.s.passages(["baseline","candidate"])}
        self.assertTrue(all(x["id"] in allowed for x in r["selected"]))
        self.assertTrue(all(x["title"].startswith(("baseline / ","candidate / ")) for x in r["selected"]))
    def test_graph_project_isolation(self):
        g=self.s.atlas_graph({**self.ident(),"collection":"baseline"})
        self.assertEqual(len(g["nodes"]),3)
        with self.assertRaisesRegex(ValueError,"outside"):
            self.s.atlas_graph({**self.ident(),"collection":"excluded"})
        with self.assertRaisesRegex(ValueError,"outside"):
            self.s.atlas_source({**self.ident(),"collection":"excluded","path":"excluded-example.md"})
    def test_graph_source_exact(self):
        self.assertEqual(self.s.atlas_source({**self.ident(),"collection":"baseline","path":"app/service.py"})["text"],FILES[0]["text"])
        with self.assertRaises(ValueError): self.s.atlas_source({**self.ident(),"collection":"baseline","path":"../secret.py"})
    def test_comparison_counts_and_symbol_changes(self):
        r=self.s.atlas_compare({**self.ident(),"baseline":"baseline","candidate":"candidate"})
        self.assertEqual(r["counts"],{"added":1,"removed":1,"changed":1,"unchanged":1})
        changed=next(f for f in r["files"] if f["kind"]=="changed")
        self.assertEqual(changed["added_symbols"][0]["name"],"another")
        self.assertEqual(changed["removed_symbols"][0]["name"],"can_access")
        self.assertNotEqual(changed["before_digest"],changed["after_digest"])
        self.assertEqual(len(self.s.nexus.rows("baseline")),3)
    def test_comparison_outside_project(self):
        for a,b in (("baseline","excluded"),("baseline","baseline"),("missing","candidate")):
            with self.assertRaises(ValueError):self.s.atlas_compare({**self.ident(),"baseline":a,"candidate":b})
    def test_last_source_deletion_unlinks_and_bumps_revision(self):
        only=self.s.atlas.save({"name":"Excluded demo","collections":["excluded"]})
        row=self.s.nexus.rows("excluded")[0]
        self.s.nexus_delete({"id":row["id"]})
        changed=next(p for p in self.s.atlas.list()["projects"] if p["id"]==only["id"])
        self.assertEqual(changed["collections"],[]);self.assertEqual(changed["revision"],2)
        self.s.nexus_import({"collection":"excluded","files":[{"path":"new.md","text":"Different data"}]})
        self.assertEqual(next(p for p in self.s.atlas.list()["projects"] if p["id"]==only["id"])["collections"],[])
    def test_partial_source_deletion_keeps_membership(self):
        self.s.nexus_delete({"id":self.s.nexus.rows("baseline")[0]["id"]})
        p=self.s.atlas.list()["projects"][0]
        self.assertEqual(p["collections"],["baseline","candidate"]);self.assertEqual(p["revision"],1)
    def test_empty_project_retrieval_refused(self):
        p=self.s.atlas.save({"name":"Empty"})
        with self.assertRaises(ValueError):self.s.atlas_retrieve({**p,"query":"test"})
    def test_public_forge_actual_source(self):
        root=Path(__file__).resolve().parent
        files=[{"path":n,"text":(root/n).read_text(encoding="utf-8")} for n in ("forge_rag.py","forge_vectors.py","forge_hybrid.py","evaluate_hybrid.py")]
        self.s.nexus_import({"collection":"forge-public","files":files})
        self.s.nexus_import({"collection":"forge-comparison","files":[{**f,"text":f["text"]+("\n# Atlas synthetic comparison annotation.\n" if f["path"]=="forge_hybrid.py" else "")} for f in files]})
        p=self.s.atlas.save({"name":"Forge public code","collections":["forge-public","forge-comparison"]})
        graph=self.s.atlas_graph({**p,"collection":"forge-public"});self.assertEqual(len(graph["nodes"]),4)
        self.assertIn(("forge_vectors.py","forge_rag.py"),{(e["from"],e["to"]) for e in graph["edges"]})
        r=self.s.atlas_retrieve({**p,"query":"feature_vector signed feature hashing trigrams"})
        self.assertIn("forge_vectors.py",r["selected"][0]["title"])
        c=self.s.atlas_compare({**p,"baseline":"forge-public","candidate":"forge-comparison"})
        self.assertEqual(c["counts"],{"added":0,"removed":0,"changed":1,"unchanged":3})
    def test_local_launcher_doctor(self):
        from forge import doctor
        self.assertTrue(doctor()["ready"])

if __name__=="__main__":unittest.main()

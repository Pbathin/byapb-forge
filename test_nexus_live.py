"""Opt-in real two-model benchmarking, scoped code retrieval and persistent reuse."""
import json
import tempfile
from pathlib import Path
from studio_core import Studio

def main():
    models=["all-minilm:v2","all-minilm:33m"]
    with tempfile.TemporaryDirectory() as tmp:
        db=Path(tmp)/"nexus-live.sqlite"
        s=Studio(db,True)
        s.nexus_import({"collection":"synthetic","files":[
            {"path":"app/service.py","text":"from .policy import allow_tenant\ndef get_record(actor, record):\n    return record if allow_tenant(actor, record) else None"},
            {"path":"app/policy.py","text":"def allow_tenant(actor, record):\n    return actor['tenant'] == record['tenant']"},
            {"path":"README.md","text":"# Tenant boundaries\nService checks the policy before returning records."}]})
        q={"query":"allow_tenant record tenant","scope":"nexus:synthetic","embedding":models[0]}
        r=s.retrieve(q)
        assert r["selected"] and r["embedding"]=="ollama" and r["index_storage"]=="built"
        assert s.nexus.summary()["indexes"]
        reopened=Studio(db,True)
        again=reopened.retrieve(q)
        assert again["index_storage"]=="persistent reuse" and again["selected"][0]["id"]==r["selected"][0]["id"]
        print(json.dumps({"live_scoped_retrieval":again["selected"][0]["title"],"persistent_restart":again["index_storage"],"dimensions":reopened.nexus.summary()["indexes"][0]["dimensions"],"stored_bytes":reopened.nexus.summary()["indexes"][0]["bytes"]}),flush=True)
        base=reopened.cortex_source({"collection":"synthetic","path":"app/policy.py"})
        impact=reopened.cortex_impact({"collection":"synthetic","path":"app/policy.py","base_digest":base["digest"],"proposed":"def allow_tenant(actor, record): return False","chat":"qwen2.5:0.5b-instruct-q4_K_M"})
        assert impact["affected"] and impact["ai_summary"]["mode"] in ("generated","extractive")
        assert reopened.cortex_source({"collection":"synthetic","path":"app/policy.py"})["digest"]==base["digest"]
        print(json.dumps({"impact_review_mode":impact["ai_summary"]["mode"],"affected":impact["affected"]}),flush=True)
        reopened.nexus_import({"collection":"synthetic","files":[{"path":"app/policy.py","text":"def allow_tenant(actor, record): return actor['tenant'] == record['tenant'] and record['active']"}]})
        partial=Studio(db,True).retrieve(q)
        assert partial["index_storage"]=="incremental reuse" and partial["reused_passages"]>0 and partial["embedded_passages"]>0
        print(json.dumps({"incremental_index":partial["index_storage"],"reused_passages":partial["reused_passages"],"embedded_passages":partial["embedded_passages"]}),flush=True)
        runtime=reopened.cortex_runtime();assert runtime["connected"]
        print(json.dumps({"running_model_count":len(runtime["models"]),"reusable_vectors":runtime["incremental"]["entries"]}),flush=True)
        root=Path(__file__).resolve().parent
        paths=["forge_rag.py","forge_vectors.py","forge_hybrid.py","evaluate_hybrid.py"]
        reopened.nexus_import({"collection":"forge-public","files":[{"path":path,"text":(root/path).read_text(encoding="utf-8")} for path in paths]})
        project=reopened.atlas.save({"name":"Public Forge source","collections":["forge-public"]})
        atlas=reopened.atlas_retrieve({"id":project["id"],"revision":project["revision"],"query":"feature_vector signed feature hashing trigrams","embedding":models[0]})
        assert atlas["embedding"]=="ollama" and atlas["selected"]
        assert all(x["title"].startswith("forge-public / ") for x in atlas["selected"])
        assert any("forge_vectors.py" in x["title"] for x in atlas["selected"])
        print(json.dumps({"atlas_live_real_files":len(paths),"atlas_live_source":atlas["selected"][0]["title"],"atlas_live_embedding":atlas["embedding"],"atlas_live_selected":len(atlas["selected"])}),flush=True)
        report=reopened.benchmark({"models":models})
        assert len(report["reports"])==4 and all("error" not in row for row in report["reports"])
        for row in report["reports"]:
            print(json.dumps({"benchmark_model":row["name"],"top1":row["top1"],"hit_at_3":row["hit_at_3"],"abstained":row["abstained"],"mrr":row["mrr"],"build_ms":row["build_ms"],"p50_ms":row["p50_ms"],"p95_ms":row["p95_ms"]}),flush=True)
        first=reopened.nexus.rows("synthetic")[0]
        reopened.nexus_delete({"id":first["id"]})
        assert reopened.nexus.summary()["indexes"]==[]
        print("Live source deletion cleared persisted indexes.",flush=True)

if __name__=="__main__":main()

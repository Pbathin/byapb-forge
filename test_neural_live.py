"""Explicit live CPU model smoke: no mocks or model downloads inside Forge."""
import json
import tempfile
from pathlib import Path
from neural_engine import require_model,stream_chat,plan_tools
from forge_vectors import ollama_embeddings
from studio_core import Studio

def main():
    embed="all-minilm:v2"
    chat="qwen2.5:0.5b-instruct-q4_K_M"
    require_model(embed);require_model(chat)
    vectors=ollama_embeddings(embed,timeout=90)(["Protect tenant data","Isolate customer records","Bake a cake"])
    cosine=lambda a,b:sum(x*y for x,y in zip(a,b))
    related,unrelated=cosine(vectors[0],vectors[1]),cosine(vectors[0],vectors[2])
    assert len(vectors)==3 and len(vectors[0])>32 and related>unrelated
    print(json.dumps({"actual_embedding_dimensions":len(vectors[0]),"related_cosine":round(related,4),"unrelated_cosine":round(unrelated,4)}),flush=True)
    pieces=list(stream_chat(chat,[{"role":"user","content":"Say hello in four words."}],max_tokens=32))
    assert pieces and "".join(pieces).strip()
    print(json.dumps({"actual_chat_fragments":len(pieces),"characters":len("".join(pieces))}),flush=True)
    with tempfile.TemporaryDirectory() as t:
        s=Studio(Path(t)/"smoke.sqlite",allow_ollama=True)
        # Semantic hybrid uses live vectors; current fixture is synthetic.
        result=s.retrieve({"query":"How should I retry transient errors?","scope":"sample","embedding":embed})
        assert result["embedding"]=="ollama" and result["selected"]
        print(json.dumps({"actual_semantic_top":result["selected"][0]["id"],"retrieval_ms":result["elapsed_ms"]}),flush=True)
        events=list(s.chat_events({"query":"What is safe to retry?","scope":"sample","embedding":embed,"chat":chat}))
        assert events[-1]["type"]=="final"
        print(json.dumps({"grounded_chat_mode":events[-1]["result"]["mode"],"deltas":sum(e["type"]=="delta" for e in events),"generation":events[-1]["result"].get("generation","none")}),flush=True)
        # A compact model can propose an invalid plan; report failure honestly. Valid plans execute only after validation.
        try:
            agent=s.neural_agent({"query":"Find evidence about retry policy.","scope":"sample","chat":chat,"embedding":embed})
            print(json.dumps({"live_agent_tools":len(agent["tool_results"]),"final_mode":agent["result"]["mode"]}),flush=True)
            assert 1<=len(agent["tool_results"])<=3
        except ValueError as exc:
            print("Live planner rejected safely:",str(exc)[:160],flush=True)
        evaluation=s.evaluate(embed)
        report=evaluation["semantic_hybrid"]
        print(json.dumps({"semantic_evaluation":{"queries":report["queries"],"top1":report["top1"],"hit_at_3":report["hit_at_3"],"abstained":report["abstained"],"mrr":report["mrr"]}}),flush=True)
if __name__=="__main__":main()

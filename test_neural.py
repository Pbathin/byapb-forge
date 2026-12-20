"""Offline contract, streaming and boundary verification; no model downloads."""
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import neural_engine as n
from studio_core import Studio
from studio_server import make_server

RESULT={"mode":"extractive","answer":"[sample:L1-L3] Evidence","citations":["sample:L1-L3"],"evidence":[{"id":"sample:L1-L3","text":"Evidence","title":"Sample"}],"selected":[]}
class Response(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self,*args): self.close()

class NeuralContracts(unittest.TestCase):
    def test_local_models_only(self):
        with patch.object(n,'local_json',return_value={"models":[{"name":"all-minilm:latest","digest":"x"},{"name":"x-cloud"},{"name":"remote","remote_host":"https://example.test"},{"name":"remote2","remote_model":"remote"}]}):
            self.assertEqual(n.installed_models(),[{"name":"all-minilm:latest","digest":"x"}])
    def test_require_model_alias(self):
        self.assertEqual(n.require_model("all-minilm",[{"name":"all-minilm:latest","digest":"x"}])["digest"],"x")
        for name in ("x-cloud","https://evil.test","missing"):
            with self.assertRaises(ValueError): n.require_model(name,[])
    def test_stream_actual_fragments(self):
        rows=[{"message":{"content":"Hello "},"done":False},{"message":{"content":"world"},"done":False},{"message":{"content":""},"done":True}]
        with patch.object(n.OPENER,'open',return_value=Response(b''.join(json.dumps(r).encode()+b'\n' for r in rows))) as op:
            self.assertEqual(list(n.stream_chat("test",[])),["Hello ","world"])
            self.assertEqual(op.call_args.args[0].full_url,n.BASE+"/api/chat")
    def test_stream_missing_done(self):
        with patch.object(n.OPENER,'open',return_value=Response(b'{"message":{"content":"partial"}}\n')):
            with self.assertRaises(ValueError): list(n.stream_chat("test",[]))
    def test_stream_reject_tools(self):
        with patch.object(n.OPENER,'open',return_value=Response(b'{"message":{"tool_calls":[1]},"done":true}\n')):
            with self.assertRaises(ValueError): list(n.stream_chat("test",[]))
    def test_oversized_stream(self):
        with patch.object(n.OPENER,'open',return_value=Response(b'x'*32769)):
            with self.assertRaises(ValueError): list(n.stream_chat("test",[]))
    def test_valid_grounding_deltas(self):
        events=list(n.grounded_events(RESULT,"Question","test",stream=lambda *_,**kw:iter(['{"answer":"Answer ','with evidence","citations":["sample:L1-L3"]}'])))
        self.assertEqual([e["type"] for e in events],["retrieval","delta","delta","final"])
        self.assertEqual(events[-1]["result"]["mode"],"generated")
    def test_invalid_citation_fallback(self):
        for invalid in ('{"answer":"No citation","citations":[]}','{"answer":"Invalid","citations":["other:L1-L3"]}','{"answer":"Fake [other:L1-L3]","citations":["sample:L1-L3"]}'):
            events=list(n.grounded_events(RESULT,"Question","test",stream=lambda *_,**kw:iter([invalid])))
            self.assertEqual(events[-1]["result"]["mode"],"extractive")
            self.assertEqual(events[-1]["result"]["answer"],RESULT["answer"])
    def test_fragmented_json_prefix(self):
        self.assertEqual(n.partial_answer('{"answer":"hello'),"hello")
        self.assertEqual(n.partial_answer('{"answer":"hello\\nworld'),"hello\nworld")
        self.assertEqual(n.partial_answer('{"answer":"hello\\u00'),"hello")
    def test_timeout_fallback(self):
        def broken(*_,**kw):
            yield "Draft"
            raise TimeoutError()
        self.assertEqual(list(n.grounded_events(RESULT,"Q","test",stream=broken))[-1]["result"]["mode"],"extractive")
    def test_abstention_does_not_call_model(self):
        def fail(*_,**kw): raise AssertionError("model invoked")
        events=list(n.grounded_events({**RESULT,"mode":"abstain"},"Q","test",stream=fail))
        self.assertEqual([e["type"] for e in events],["retrieval","final"])
    def test_history_bounds(self):
        self.assertEqual(n.validate_history([{"question":"Q","answer":"A"}]),[{"question":"Q","answer":"A"}])
        for invalid in ([{"question":"q","answer":"x"*2001}],[{"question":"q"}],[{"question":"q","answer":"a"}]*5):
            with self.assertRaises(ValueError):n.validate_history(invalid)
    def test_plan_allowlist(self):
        self.assertEqual(n.validate_plan({"steps":[{"tool":"compare_rankings","query":"retry"}]})[0]["tool"],"compare_rankings")
        for bad in ("shell","upload","delete",["retrieve_evidence"]):
            with self.assertRaises(ValueError): n.validate_plan({"steps":[{"tool":"retrieve_evidence","query":"retry"},{"tool":bad,"query":"test"}]})
    def test_plan_extra_fields_rejected(self):
        with self.assertRaises(ValueError):n.validate_plan({"steps":[{"tool":"retrieve_evidence","query":"retry","url":"https://evil.test"}]})
    def test_plan_json_schema(self):
        with patch.object(n,'local_json',return_value={"message":{"content":json.dumps({"steps":[{"tool":"retrieve_evidence","query":"retry"}]})}}) as req:
            self.assertEqual(len(n.plan_tools("model","test")),1)
            self.assertIsInstance(req.call_args.args[1]["format"],dict)

class NeuralService(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.s=Studio(Path(self.tmp.name)/"test.sqlite")
    def tearDown(self):self.tmp.cleanup()
    def test_offline_stream(self):
        events=list(self.s.chat_events({"query":"retry errors"}))
        self.assertEqual([e["type"] for e in events],["retrieval","final"])
    def test_opt_in(self):
        self.assertEqual(self.s.models()["enabled"],False)
        with self.assertRaises(ValueError):self.s.chat_events({"query":"retry","chat":"model"})
    def test_conversation_context(self):
        r=list(self.s.chat_events({"query":"What about errors?","history":[{"question":"Retry transient errors","answer":"prior"}],"followup":True}))[-1]["result"]
        self.assertEqual(r["query"],"What about errors?")
        self.assertTrue(r["selected"])
    def test_semantic_cache(self):
        self.s.allow_ollama=True
        from forge_vectors import feature_embeddings
        with patch("studio_core.require_model",return_value={"name":"test","digest":"abc"}),patch("studio_core.ollama_embeddings",return_value=feature_embeddings) as embed:
            a=self.s.semantic_index(self.s.builtin,"test",.55)
            b=self.s.semantic_index(self.s.builtin,"test",.55)
            self.assertIs(a,b);self.assertEqual(embed.call_count,1)
    def test_retrieval_threshold_bounds(self):
        for threshold in (True,0,1,float("nan")):
            with self.assertRaises(ValueError):self.s.retrieve({"query":"retry","threshold":threshold})
    def test_evaluation_metrics(self):
        report=self.s.evaluate()
        self.assertEqual(report["hybrid"]["top1"],33)
        self.assertEqual(report["hybrid"]["false_positive_unknown"],0)
    def test_reject_plan_before_any_execution(self):
        self.s.allow_ollama=True
        with patch("studio_core.require_model"),patch("studio_core.plan_tools",return_value=[{"tool":"retrieve_evidence","query":"retry"},{"tool":"shell","query":"test"}]),patch.object(self.s,"retrieve") as r:
            with self.assertRaises(ValueError):self.s.neural_agent({"query":"retry","chat":"model"})
            r.assert_not_called()
    def test_valid_agent_uses_bounded_evidence(self):
        self.s.allow_ollama=True
        with patch("studio_core.require_model"),patch("studio_core.plan_tools",return_value=[{"tool":"retrieve_evidence","query":"tenant boundary"}]),patch("studio_core.grounded_events",side_effect=lambda result,*args:iter([{"type":"final","result":result}])):
            r=self.s.neural_agent({"query":"retry transient errors","chat":"model"})
            self.assertTrue(any("tenant-boundary" in c for c in r["result"]["citations"]))
            self.assertEqual(len(r["tool_results"]),1)

class NeuralHTTP(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.server=make_server(0,Path(self.tmp.name)/"test.sqlite")
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.base=f"http://127.0.0.1:{self.server.server_address[1]}"
    def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()
    def req(self,path,payload=None,origin=None):
        return Request(self.base+path,data=None if payload is None else json.dumps(payload).encode(),headers={"Content-Type":"application/json","Origin":origin or self.base})
    def test_stream_mime_and_final(self):
        with urlopen(self.req("/api/chat-stream",{"query":"retry"})) as r:
            self.assertEqual(r.headers.get_content_type(),"application/x-ndjson")
            rows=[json.loads(line) for line in r]
        self.assertEqual(rows[-1]["type"],"final")
    def test_cross_origin_stream(self):
        with self.assertRaises(HTTPError) as cm:urlopen(self.req("/api/chat-stream",{"query":"retry"},"https://evil.test"))
        self.assertEqual(cm.exception.code,403)
    def test_bad_history_rejected_before_headers(self):
        with self.assertRaises(HTTPError) as cm:urlopen(self.req("/api/chat-stream",{"query":"retry","history":"invalid"}))
        self.assertEqual(cm.exception.code,400)
    def test_no_model_discovery_by_default(self):
        with urlopen(self.req("/api/models")) as r:self.assertEqual(json.load(r),{"enabled":False,"connected":False,"models":[]})

if __name__=="__main__":unittest.main()

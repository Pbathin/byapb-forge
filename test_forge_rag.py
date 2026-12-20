import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from forge_rag import (
    DEFAULT_CORPUS, MAX_CORPUS_BYTES, MODEL_ENDPOINT, LexicalIndex,
    Passage, answer, load_corpus, ollama_generator, tokens, NoRedirect
)


class RetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = LexicalIndex(load_corpus(DEFAULT_CORPUS))

    def test_tokenization(self):
        self.assertEqual(tokens("How can I RETRY errors?"), ["retry", "errors"])

    def test_retrieval_top_rank(self):
        expected = [
            ("retry transient errors", "retry-policy"),
            ("deny cross tenant administrators", "tenant-boundary"),
            ("idempotency request fingerprint", "idempotency"),
            ("redact access tokens credentials", "logging"),
            ("retrieved evidence citations", "rag"),
            ("domain policies infrastructure adapters", "architecture"),
        ]
        for query, source in expected:
            with self.subTest(query=query):
                self.assertEqual(self.index.search(query)[0].passage.source_id, source)

    def test_unknown_question_abstains(self):
        result = answer("photosynthesis chlorophyll sunlight", self.index)
        self.assertEqual(result["mode"], "abstain")
        self.assertEqual(result["citations"], [])

    def test_stopword_only_abstains(self):
        self.assertEqual(answer("how is it", self.index)["mode"], "abstain")

    def test_bounds(self):
        for query in ["", "a" * 501]:
            with self.assertRaises(ValueError):
                self.index.search(query)
        with self.assertRaises(ValueError):
            self.index.search("retry", limit=0)

    def test_offline_is_extract_not_generated(self):
        result = answer("retry transient errors", self.index)
        self.assertEqual(result["mode"], "extractive")
        self.assertTrue(all(s["text"] in result["answer"] for s in result["evidence"]))

    def test_model_adapter_receives_only_retrieved_sources(self):
        def model(query, sources):
            self.assertEqual(query, "retry transient errors")
            self.assertTrue(sources)
            return {"answer": "Use bounded retries.", "citations": [sources[0]["id"]]}
        result = answer("retry transient errors", self.index, model)
        self.assertEqual(result["mode"], "generated")
        self.assertEqual(result["citations"], ["retry-policy:L1-L3"])

    def test_no_model_called_on_no_evidence(self):
        model = MagicMock()
        self.assertEqual(answer("photosynthesis", self.index, model)["mode"], "abstain")
        model.assert_not_called()

    def test_model_fabricated_citation_rejected(self):
        with self.assertRaises(ValueError):
            answer("retry", self.index, lambda *_: {"answer": "fake", "citations": ["not-supplied:L1-L1"]})

    def test_model_non_json_and_empty_citations_rejected(self):
        for output in ["not an object", {"answer": "claim", "citations": []}]:
            with self.subTest(output=output), self.assertRaises(ValueError):
                answer("retry", self.index, lambda *_: output)

    def test_passage_lines_stable(self):
        p = Passage("test", "Title", 2, 4, "content")
        self.assertEqual(p.citation, "test:L2-L4")

    def test_duplicate_ids_and_oversized_input_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "corpus.json"
            document = {"id": "a", "title": "A", "text": "one\ntwo"}
            file.write_text(json.dumps([document, document]), encoding="utf8")
            with self.assertRaises(ValueError):
                load_corpus(file)
            file.write_bytes(b" " * (MAX_CORPUS_BYTES + 1))
            with self.assertRaises(ValueError):
                load_corpus(file)

    def test_chunk_line_offsets(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "corpus.json"
            file.write_text(json.dumps([{"id": "a", "title": "A", "text": "one\ntwo\nthree\nfour"}]), encoding="utf8")
            self.assertEqual([p.citation for p in load_corpus(file)], ["a:L1-L3", "a:L4-L4"])


class LocalModelTests(unittest.TestCase):
    def test_cloud_and_url_like_model_names_refused(self):
        for name in ["gpt-oss:120b-cloud", "a:cloud", "https://example.invalid/model", "/file"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                ollama_generator(name)

    @patch("forge_rag.request.build_opener")
    def test_local_chat_contract(self, build_opener):
        # No network or actual model. Verify the HTTP request and response contract.
        response = build_opener.return_value.open.return_value.__enter__.return_value
        response.read.return_value = json.dumps({"message": {"content": '{"answer":"answer","citations":["x:L1-L1"]}'}}).encode()
        generate = ollama_generator("qwen2.5-coder:3b")
        result = generate("question", [{"id": "x:L1-L1", "title": "x", "text": "evidence"}])
        self.assertEqual(result["citations"], ["x:L1-L1"])
        sent = build_opener.return_value.open.call_args.args[0]
        self.assertEqual(sent.full_url, MODEL_ENDPOINT)
        self.assertEqual(sent.get_method(), "POST")
        payload = json.loads(sent.data)
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["format"], "json")
        self.assertNotIn("tools", payload)
        self.assertEqual(build_opener.call_args.args[0].proxies, {})
        self.assertIsInstance(build_opener.call_args.args[1], NoRedirect)


if __name__ == "__main__":
    unittest.main()

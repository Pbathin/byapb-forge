import json
import math
import unittest
from unittest.mock import patch
from forge_rag import DEFAULT_CORPUS, LexicalIndex, answer, load_corpus
from forge_vectors import EMBED_ENDPOINT, HybridIndex, feature_vector, feature_embeddings, normalize, ollama_embeddings


class VectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.passages = load_corpus(DEFAULT_CORPUS)
        cls.index = HybridIndex(cls.passages)

    def test_vectors_deterministic_and_normalized(self):
        vector = feature_vector("tenant scope role")
        self.assertEqual(vector, feature_vector("tenant scope role"))
        self.assertEqual(len(vector), 1024)
        self.assertAlmostEqual(sum(v*v for v in vector), 1)

    def test_stopwords_no_features(self):
        self.assertFalse(any(feature_vector("what is it")))

    def test_invalid_vectors(self):
        for v in [[], [0,0], [math.nan], [math.inf], [True], [10**1000], ["x"]]:
            with self.subTest(v=str(v)[:80]), self.assertRaises(ValueError):
                normalize(v)

    def test_large_finite_values_normalize(self):
        self.assertEqual(normalize([1e308, 0]), (1.0, 0.0))

    def test_hybrid_recovers_morphological_variant(self):
        q = "tenant-scoping authorizing"
        self.assertEqual(LexicalIndex(self.passages).search(q), [])
        self.assertEqual(self.index.search(q)[0].passage.source_id, "tenant-boundary")

    def test_rank_fusion_no_duplicate_source(self):
        result = self.index.search("retry transient error")
        citations = [m.passage.citation for m in result]
        self.assertEqual(len(citations), len(set(citations)))
        self.assertEqual(result[0].passage.source_id, "retry-policy")

    def test_abstain_when_no_evidence(self):
        self.assertEqual(answer("panda bamboo habitat", self.index)["mode"], "abstain")

    def test_vector_dimension_mismatch(self):
        def wrong_count(_): return [(1.0,)]
        with self.assertRaises(ValueError):
            HybridIndex(self.passages, wrong_count)
        def inconsistent(items):
            return [(1.0,) if n % 2 else (1.0, 0.0) for n,_ in enumerate(items)]
        with self.assertRaises(ValueError):
            HybridIndex(self.passages, inconsistent)

    def test_query_embedder_shape_rejected(self):
        def broken(items): return feature_embeddings(items) if len(items)>1 else [(1.0,)]
        with self.assertRaises(ValueError):
            HybridIndex(self.passages, broken).search("tenant")

    def test_bounds(self):
        for q in ["", "x"*501]:
            with self.assertRaises(ValueError):
                self.index.search(q)
        with self.assertRaises(ValueError):
            self.index.search("tenant", 6)

    @patch("forge_vectors.request.build_opener")
    def test_mock_local_embeddings_contract(self, build):
        response = build.return_value.open.return_value.__enter__.return_value
        response.read.return_value = b'{"embeddings":[[3,4],[0,2]]}'
        embed = ollama_embeddings("nomic-embed-text")
        result = embed(["first","second"])
        self.assertAlmostEqual(result[0][0],0.6)
        self.assertAlmostEqual(result[0][1],0.8)
        self.assertEqual(result[1],(0.0,1.0))
        req=build.return_value.open.call_args.args[0]
        self.assertEqual(req.full_url,EMBED_ENDPOINT)
        payload=json.loads(req.data)
        self.assertEqual(payload["input"],["first","second"])
        self.assertFalse(payload["truncate"])
        self.assertEqual(build.call_args.args[0].proxies,{})

    @patch("forge_vectors.request.build_opener")
    def test_mock_malformed_or_dimension_mismatch_rejected(self, build):
        response=build.return_value.open.return_value.__enter__.return_value
        embed=ollama_embeddings("nomic-embed-text")
        for raw in [b'{"embeddings":[]}',b'{"embeddings":[[1],[1,2]]}',b'{"embeddings":[[0],[0]]}']:
            response.read.return_value=raw
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                embed(["a","b"])

    def test_cloud_model_rejected(self):
        for model in ["embeddinggemma:cloud","https://example.invalid/model","abc-cloud"]:
            with self.assertRaises(ValueError):
                ollama_embeddings(model)

if __name__ == "__main__":
    unittest.main()

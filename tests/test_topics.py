from __future__ import annotations

import copy
import json
import math
import tempfile
import unittest
from pathlib import Path

from careerlens.topics import (
    DEFAULT_CATALOG, TOPIC_DIR, TopicCatalog, build_catalog, normalized,
    summarize_catalog, tokenize,
)


class TopicCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.built = build_catalog()
        cls.catalog = TopicCatalog.load()

    def test_hierarchy_preserves_every_reference_subarea_once(self):
        reference = json.loads((TOPIC_DIR / "reference_taxonomy.json").read_text(encoding="utf-8"))
        topics = self.built["topics"]
        preserved = [topic["reference_subarea"] for topic in topics if topic["reference_subarea"]]
        self.assertEqual(len(topics), 100)
        self.assertEqual(len(preserved), 71)
        self.assertEqual(len(set(preserved)), len(preserved))
        self.assertEqual(set(preserved), set(reference["subarea_keywords"]))
        self.assertEqual(self.built["extension_topic_count"], 29)
        self.assertEqual(len(self.built["domains"]), 16)
        self.assertFalse(self.built["fitted_to_corpus"])
        for topic in topics:
            if topic["reference_subarea"]:
                originals = reference["subarea_keywords"][topic["reference_subarea"]]
                self.assertTrue({normalized(term) for term in originals}.issubset(
                    {keyword["text"] for keyword in topic["keywords"]}))

    def test_every_distribution_is_normalized_on_one_shared_vocabulary(self):
        vocabulary = set(self.built["vocabulary"])
        for topic in self.built["topics"]:
            with self.subTest(topic=topic["id"]):
                words = topic["word_probabilities"]
                self.assertEqual(set(words), vocabulary)
                self.assertAlmostEqual(math.fsum(words.values()), 1.0, places=12)
                self.assertTrue(all(math.isfinite(p) and 0 < p < 1 for p in words.values()))
                self.assertAlmostEqual(math.fsum(k["probability"] for k in topic["keywords"]), 1.0, places=12)
                keyword_texts = [k["text"] for k in topic["keywords"]]
                self.assertEqual(len(keyword_texts), len(set(keyword_texts)))

    def test_saved_outputs_are_exactly_reproducible(self):
        self.assertEqual(self.catalog.data, self.built)
        self.assertEqual(build_catalog(), self.built)
        summary = json.loads((TOPIC_DIR.parents[1] / "outputs" / "topics" / "topic_summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary, summarize_catalog(self.built))

    def test_technical_tokens_are_distinct_and_not_substrings(self):
        self.assertEqual(tokenize("C C++ C# Java JavaScript .NET Node.js CI/CD FP&A"),
                         ["c", "c++", "c#", "java", "javascript", ".net", "node.js", "ci/cd", "fp&a"])
        self.assertEqual(tokenize("the multi-agent system WITH tools"), ["multi", "agent", "system", "tools"])
        self.assertNotIn("java", tokenize("JavaScript"))

    def test_lookup_resolves_exact_ids_labels_and_bilingual_aliases(self):
        for name in ("information_retrieval", "Information Retrieval", "信息检索", "IR"):
            self.assertEqual(self.catalog.get(name)["id"], "information_retrieval")
        self.assertEqual(self.catalog.get("c/c++")["id"], "cpp_programming")
        self.assertEqual(self.catalog.get("理论计算机科学与离散数学")["id"], "theory_discrete_math")
        with self.assertRaises(KeyError):
            self.catalog.get("some unlisted topic")

    def test_topic_specific_words_exceed_background_and_oov_is_explicit(self):
        p = self.catalog.word_probability
        self.assertGreater(p("information_retrieval", "BM25"), p("analog_electronics", "bm25"))
        self.assertGreater(p("data_engineering", "etl"), p("audit_assurance", "etl"))
        self.assertGreater(p("cpp_programming", "C++"), p("java_programming", "c++"))
        self.assertGreater(p("audit_assurance", "audit"), p("computer_vision", "audit"))
        self.assertEqual(p("information_retrieval", "nonexistent_word_123"), 0.0)
        self.assertEqual(p("information_retrieval", "the"), 0.0)
        with self.assertRaises(ValueError):
            p("information_retrieval", "information retrieval")

    def test_invalid_stored_distributions_fail_validation(self):
        for change in ("nan", "negative", "sum", "missing_word"):
            with self.subTest(change=change):
                broken = copy.deepcopy(self.built)
                probabilities = broken["topics"][0]["word_probabilities"]
                word = next(iter(probabilities))
                if change == "nan":
                    probabilities[word] = float("nan")
                elif change == "negative":
                    probabilities[word] = -0.1
                elif change == "sum":
                    probabilities[word] += 0.1
                else:
                    del probabilities[word]
                with self.assertRaises(ValueError):
                    TopicCatalog(broken)


class WeightedPhraseMathTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name)
        reference = {
            "source_project": "hand_computed_test_fixture", "source_sha256": "fixture",
            "subarea_keywords": {"A": ["apple", "pear pear"], "B": ["banana"]},
            "canonical_aliases": {},
        }
        self.seeds = {
            "model_kind": "manually_seeded_topic_word_prior", "reference_snapshot": "reference.json",
            "weight_policy": {"core": 15, "related": 8, "supporting": 3,
                              "reference_keyword_default_tier": "related", "note": "Test weights."},
            "smoothing_lambda": 0.05, "domains": [{"id": "fruit", "label": "Fruit"}],
            "topics": [
                {"id": "topic_a", "label": "A", "label_zh": "甲", "domain_id": "fruit",
                 "description": "Fixture A", "reference_subarea": "A", "aliases": [],
                 "keywords": {"core": ["apple pear"], "related": ["apple"], "supporting": ["pear pear"]}},
                {"id": "topic_b", "label": "B", "label_zh": "乙", "domain_id": "fruit",
                 "description": "Fixture B", "reference_subarea": "B", "aliases": [],
                 "keywords": {"core": ["banana"], "related": ["apple"], "supporting": []}},
            ],
        }
        (self.folder / "reference.json").write_text(json.dumps(reference), encoding="utf-8")

    def build(self):
        path = self.folder / "seeds.json"
        path.write_text(json.dumps(self.seeds), encoding="utf-8")
        return TopicCatalog(build_catalog(path))

    def test_weighted_phrases_split_mass_without_long_phrase_or_repeat_bias(self):
        catalog = self.build()
        # A: apple = 15/2 + 8 = 15.5; pear = 15/2 + 3 = 10.5; total = 26.
        # The repeated-token phrase 'pear pear' adds 3, not 6.
        self.assertEqual(catalog.data["vocabulary"], ["apple", "banana", "pear"])
        self.assertAlmostEqual(catalog.word_probability("topic_a", "apple"), 0.95 * 15.5 / 26 + 0.05 / 3)
        self.assertAlmostEqual(catalog.word_probability("topic_a", "pear"), 0.95 * 10.5 / 26 + 0.05 / 3)
        self.assertAlmostEqual(catalog.word_probability("topic_a", "banana"), 0.05 / 3)
        phrases = {item["text"]: item for item in catalog.get("topic_a")["keywords"]}
        self.assertAlmostEqual(phrases["apple pear"]["probability"], 15 / 26)
        self.assertAlmostEqual(phrases["apple"]["probability"], 8 / 26)
        self.assertAlmostEqual(phrases["pear pear"]["probability"], 3 / 26)
        self.assertEqual(phrases["pear pear"]["sources"], ["reference", "curated"])

    def test_bad_weights_or_smoothing_are_rejected(self):
        for key, value in (("core", -1), ("related", float("nan")), ("supporting", 0)):
            with self.subTest(key=key):
                self.seeds["weight_policy"][key] = value
                with self.assertRaises(ValueError):
                    self.build()
                self.seeds["weight_policy"][key] = {"core": 15, "related": 8, "supporting": 3}[key]
        for value in (0, 1, -0.1, float("nan")):
            self.seeds["smoothing_lambda"] = value
            with self.assertRaises(ValueError):
                self.build()

    def test_lost_reference_topic_and_duplicate_ids_are_rejected(self):
        removed = self.seeds["topics"].pop()
        with self.assertRaises(ValueError):
            self.build()
        self.seeds["topics"].append(removed)
        self.seeds["topics"][1]["id"] = "topic_a"
        with self.assertRaises(ValueError):
            self.build()


if __name__ == "__main__":
    unittest.main()

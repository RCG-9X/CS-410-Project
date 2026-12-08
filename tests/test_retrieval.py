from __future__ import annotations

import unittest
from unittest.mock import patch

from careerlens.retrieval import OpportunityIndex, default_index, tokenize
from careerlens.server import example_profile
from careerlens.topics import TopicCatalog
from scripts.evaluate_retrieval import make_pool, metrics, score_pool


def ids(result):
    return [item["doc_id"] for item in result["results"]]


def fixture():
    raw, analysis = {}, {}
    countries = {
        "SG": {"country": "Singapore", "region": "Southeast Asia"},
        "TH": {"country": "Thailand", "region": "Southeast Asia"},
        "US": {"country": "United States", "region": "North America"},
    }

    def add(doc_id, title, company, content, code, scores=None, kind="internship"):
        raw[doc_id] = {"title": title, "company": company, "content": content, "source_url": "https://example.com/" + doc_id}
        analysis[doc_id] = {
            "summary": content, "locations": [countries[code]] if code else [],
            "country_codes": [code] if code else [], "opportunity_type": kind,
        }
        if scores is not None:
            analysis[doc_id]["topic_scores"] = scores

    add("sea", "Protocol intern", "Wire Labs", "Maintain TCP/IP and troubleshoot switches", "SG", {"networking": 3})
    add("us", "Networking intern", "Wire Labs", "Networking and wireless protocol duties", "US", {"networking": 3})
    add("unknown", "Network intern", "Wire Labs", "Network routing", None, {"networking": 3})
    add("research", "Networking fellow", "Wire Labs", "Networking research in switches", "TH", {"networking": 3}, "research_internship")
    add("graduate", "Graduate trainee", "New Road", "Structured rotations", "US", {}, "graduate_development_program")
    add("marketing", "Marketing intern", "Blue Studio", "Marketing intern supporting ad campaigns", "US", {"digital_marketing": 3})
    add("data", "Data pipeline intern", "New Road", "Data pipeline intern working in Python", "US", {"data_engineering": 3})
    add("no-vector", "C++ graphics intern", "Blue Studio", "C++ graphics intern working on meshes", "SG")
    return OpportunityIndex(raw, analysis, TopicCatalog.load(), countries)


class FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = fixture()

    def test_topic_only_recall_respects_geography_and_type(self):
        query = "东南亚的网络实习"
        self.assertNotIn("network", self.index.documents["sea"]["content"].lower())
        self.assertEqual(ids(self.index.search(query, mode="bm25")), [])
        result = self.index.search(query, mode="hybrid")
        self.assertEqual(ids(result), ["sea"])
        self.assertEqual(result["filters"]["regions"], ["Southeast Asia"])
        self.assertEqual(result["filters"]["opportunity_types"], ["internship"])
        self.assertEqual(result["query_topics"], {"networking": 1})

    def test_attribute_and_technical_search_allow_missing_vectors(self):
        self.assertEqual(ids(self.index.search("美国的毕业生项目")), ["graduate"])
        self.assertEqual(ids(self.index.search("Blue Studio C++ Singapore internship")), ["no-vector"])
        self.assertEqual(ids(self.index.search("Wire Labs networking internship in US")), ["us"])
        self.assertEqual(tokenize("C++ C# C .NET"), ["c++", "c#", "c", ".net"])
        self.assertEqual(self.index.postings["c++"]["no-vector"], 1)

    def test_profile_does_not_introduce_off_query_results(self):
        profile = {"topic_scores": {"data_engineering": 3}, "preferences": {"locations": ["Thailand"]}}
        for mode in ("bm25", "hybrid", "personalized"):
            self.assertEqual(ids(self.index.search("marketing internship", profile, mode=mode)), ["marketing"])

    def test_push_cosine_filters_and_missing_profile(self):
        profile = {"topic_scores": {"networking": 3}, "preferences": {
            "locations": ["东南亚"], "opportunity_types": ["internship"],
        }}
        self.assertEqual(ids(self.index.recommend(profile)), ["sea"])
        self.assertEqual(self.index.recommend({})["reason"], "empty_profile")
        self.assertEqual(self.index.recommend({"topic_scores": {"information_retrieval": 3}})["reason"], "no_topic_match")
        self.assertEqual(self.index.recommend({"preferences": {"locations": ["unsupported"]}})["reason"],
                         "unrecognized_location")

    def test_stable_ties_and_metric_math(self):
        self.assertEqual(ids(self.index.recommend({}, mode="generic")), sorted(self.index.documents))
        self.assertEqual(metrics(["a"], {"a": 3, "b": 0}, 2), {"precision": 0.5, "ndcg": 1.0})
        self.assertAlmostEqual(metrics(["b", "a"], {"a": 3, "b": 0}, 2)["ndcg"], 0.6309297536)

    @patch("scripts.evaluate_retrieval.fingerprint", return_value={"fixture": "fixed"})
    def test_evaluation_requires_independent_grades(self, _fingerprint):
        cases = [
            {"id": "find-networks", "task": "pull", "query": "东南亚的网络实习",
             "needs": "A networking internship in Southeast Asia.", "profile": {}},
            {"id": "suggest-networks", "task": "push",
             "needs": "A networking internship in Southeast Asia.",
             "profile": {"topic_scores": {"networking": 3}, "preferences": {
                 "locations": ["东南亚"], "opportunity_types": ["internship"],
             }}},
        ]
        pool = make_pool(self.index, cases, 1, None)
        with self.assertRaisesRegex(ValueError, "Missing or invalid relevance grade"):
            score_pool(self.index, cases, pool, [1], None)
        for entry in pool["cases"]:
            for document in entry["documents"]:
                self.assertNotIn("topic_scores", document)
                document["grade"] = {"sea": 3, "no-vector": 0}[document["doc_id"]]
        pool["judgment_provenance"] = {"method": "fixture"}
        report = score_pool(self.index, cases, pool, [1], None)
        self.assertEqual(report["judgment_provenance"], {"method": "fixture"})
        results = report["macro_average"]
        self.assertEqual(results["pull"]["bm25"]["@1"], {"precision": 0.0, "ndcg": 0.0})
        self.assertEqual(results["pull"]["hybrid"]["@1"], {"precision": 1.0, "ndcg": 1.0})
        self.assertEqual(results["push"]["generic"]["@1"], {"precision": 0.0, "ndcg": 0.0})
        self.assertEqual(results["push"]["personalized"]["@1"], {"precision": 1.0, "ndcg": 1.0})


class RealCorpusTests(unittest.TestCase):
    def test_real_corpus_profile_and_filters(self):
        index = default_index()
        self.assertEqual(len(index.documents), 1126)
        self.assertEqual(sum(not doc["topic_scores"] for doc in index.documents.values()), 225)
        profile = index.profile_context(example_profile()["profile"])
        self.assertGreater(index.recommend(profile)["total"], 0)
        self.assertEqual(index.search("美国的毕业生项目")["total"], 0)
        self.assertEqual(index.search("英国的毕业生项目")["total"], 42)
        self.assertEqual(index.search("东南亚的网络实习")["total"], 0)
        self.assertGreater(index.search("networking internship in United States", mode="hybrid")["total"], 0)

    def test_real_empty_vector_is_searchable(self):
        index = default_index()
        matches = [
            result["doc_id"]
            for result in index.search("Business Analyst", top_k=100, mode="bm25")["results"]
            if not index.documents[result["doc_id"]]["topic_scores"]
        ]
        self.assertTrue(matches)

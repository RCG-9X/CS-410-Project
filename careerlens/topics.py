"""Manual topic language-model priors, independent of profile extraction and ranking.

Build inputs live in data/topics. No LLM, external reference checkout or job corpus
is needed at runtime. Probabilities are design priors, NOT fitted corpus estimates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TOPIC_DIR = ROOT / "data" / "topics"
DEFAULT_CATALOG = TOPIC_DIR / "topic_catalog.json"
TIERS = ("core", "related", "supporting")
STOPWORDS = frozenset("a an and are as at be by for from in into is it of on or the this to using via with".split())
# Keep C++ / C# distinct from C; preserve .NET / Node.js / FP&A / CI/CD tokens.
TOKEN_PATTERN = re.compile(r"(?<!\w)(?:c\+\+|c#|\.net|[a-z0-9]+(?:[.&/][a-z0-9]+)*)(?!\w)")


def normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def tokenize(text: str) -> list[str]:
    """English, case-insensitive unigrams; hyphens split, stopwords are removed.

    No stemming, embedding, translation or substring expansion is performed.
    Chinese labels/aliases resolve topic names but are not English word evidence.
    """
    return [word for word in TOKEN_PATTERN.findall(normalized(text)) if word not in STOPWORDS]


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_catalog(seed_path: Path = TOPIC_DIR / "topic_seeds.json") -> dict[str, Any]:
    """Deterministically turn weighted keyword phrases into shared-vocabulary P(w|t)."""
    seed_path = Path(seed_path)
    seeds = _read_json(seed_path)
    reference_path = seed_path.parent / seeds["reference_snapshot"]
    reference = _read_json(reference_path)
    weights = {tier: float(seeds["weight_policy"][tier]) for tier in TIERS}
    if any(not math.isfinite(value) or value <= 0 for value in weights.values()):
        raise ValueError("Keyword weights must be finite and positive.")
    smoothing = seeds["smoothing_lambda"]
    if not isinstance(smoothing, (int, float)) or not 0 < smoothing < 1:
        raise ValueError("smoothing_lambda must be strictly between zero and one.")
    default_tier = seeds["weight_policy"]["reference_keyword_default_tier"]
    if default_tier not in TIERS:
        raise ValueError("Unknown reference keyword tier.")
    domains = {item["id"]: item for item in seeds["domains"]}
    if len(domains) != len(seeds["domains"]):
        raise ValueError("Duplicate domain id.")
    topics = []
    vocabulary: set[str] = set()
    referenced: list[str] = []

    for seed in seeds["topics"]:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", seed["id"]):
            raise ValueError(f"Invalid topic id: {seed['id']}")
        if seed["domain_id"] not in domains:
            raise ValueError(f"Unknown domain: {seed['domain_id']}")
        ref = seed["reference_subarea"]
        phrases: dict[str, dict] = {}

        def keyword(phrase: str, tier: str, origin: str) -> None:
            phrase = normalized(phrase)
            if not phrase or not tokenize(phrase):
                raise ValueError(f"Keyword has no English tokens: {phrase!r}")
            previous = phrases.get(phrase)
            # Explicit tiers override the reference's default. Duplicate curated
            # entries take the strongest tier; do not add synonym occurrences twice.
            if previous is None:
                phrases[phrase] = {"text": phrase, "tier": tier, "weight": weights[tier], "sources": [origin]}
            else:
                if origin == "curated" and ("curated" not in previous["sources"] or weights[tier] > previous["weight"]):
                    previous.update(tier=tier, weight=weights[tier])
                if origin not in previous["sources"]:
                    previous["sources"].append(origin)

        if ref:
            referenced.append(ref)
            for phrase in reference["subarea_keywords"][ref]:
                keyword(phrase, default_tier, "reference")
        if set(seed["keywords"]) != set(TIERS):
            raise ValueError(f"Unexpected keyword tiers for {seed['id']}")
        for tier in TIERS:
            for phrase in seed["keywords"][tier]:
                keyword(phrase, tier, "curated")
        if not phrases:
            raise ValueError(f"Empty keyword inventory: {seed['id']}")

        mass: Counter[str] = Counter()
        total = math.fsum(item["weight"] for item in phrases.values())
        keywords = sorted(phrases.values(), key=lambda item: (-item["weight"], item["text"]))
        for item in keywords:
            tokens = tokenize(item["text"])
            item["probability"] = item["weight"] / total
            # Each phrase contributes its weight ONCE, shared across token positions.
            for word in tokens:
                mass[word] += item["weight"] / len(tokens)
        vocabulary.update(mass)
        aliases = [seed["label"], seed["label_zh"], *seed["aliases"]]
        if ref:
            aliases += reference["canonical_aliases"].get(ref, [])
        topics.append({
            "id": seed["id"], "label": seed["label"], "label_zh": seed["label_zh"],
            "domain_id": seed["domain_id"], "description": seed["description"],
            "aliases": sorted({normalized(alias) for alias in aliases}),
            "origin": "reference_subarea_adapted" if ref else "careerlens_extension",
            "reference_subarea": ref, "keywords": keywords,
            "_seed_mass": mass, "_total_weight": total,
        })

    if len({topic["id"] for topic in topics}) != len(topics):
        raise ValueError("Duplicate topic id.")
    if len(referenced) != len(set(referenced)) or set(referenced) != set(reference["subarea_keywords"]):
        raise ValueError("Each reference subarea must be mapped exactly once.")
    if not topics or not vocabulary:
        raise ValueError("Catalog must contain topics and words.")
    words = sorted(vocabulary)
    background = smoothing / len(words)
    for topic in topics:
        mass = topic.pop("_seed_mass")
        total = topic.pop("_total_weight")
        topic["word_probabilities"] = {
            word: (1 - smoothing) * mass.get(word, 0.0) / total + background
            for word in words
        }
    catalog = {
        "schema_version": "1.0", "model_kind": seeds["model_kind"],
        "fitted_to_corpus": False,
        "topic_count": len(topics), "domain_count": len(domains), "vocabulary_size": len(words),
        "reference_topic_count": len(referenced), "extension_topic_count": len(topics) - len(referenced),
        "provenance": {
            "seed_file": seed_path.name, "seed_sha256": _sha256(seed_path),
            "reference_snapshot_file": reference_path.name, "reference_snapshot_sha256": _sha256(reference_path),
            "reference_project": reference["source_project"],
            "reference_source_sha256": reference["source_sha256"],
            "weight_note": seeds["weight_policy"]["note"],
        },
        "word_model": {
            "conditional": "P(word | topic)", "tokenizer": "careerlens.topics.tokenize/v1",
            "language": "en", "stopwords": sorted(STOPWORDS),
            "smoothing": "uniform_shared_vocabulary", "smoothing_lambda": smoothing,
            "out_of_vocabulary_probability": 0.0,
            "formula": "(1-lambda) * sum_k(weight_k * count(w,k)/len(tokens_k)) / sum_k(weight_k) + lambda/|V|",
        },
        "keyword_model": {"conditional": "P(keyword phrase | topic)", "weights": weights, "formula": "weight_k / sum_k(weight_k)"},
        "domains": seeds["domains"], "vocabulary": words, "topics": topics,
    }
    TopicCatalog(catalog)  # Validate both build output and loaded catalogs identically.
    return catalog


class TopicCatalog:
    """Read a catalog and inspect P(w|t); this does not infer a user's interests."""

    def __init__(self, data: dict[str, Any]):
        if data.get("schema_version") != "1.0":
            raise ValueError("Unsupported topic catalog schema.")
        vocabulary = data["vocabulary"]
        if not vocabulary or len(set(vocabulary)) != len(vocabulary) or len(vocabulary) != data["vocabulary_size"]:
            raise ValueError("Invalid shared vocabulary.")
        topics = {topic["id"]: topic for topic in data["topics"]}
        if not topics or len(topics) != len(data["topics"]) or len(topics) != data["topic_count"]:
            raise ValueError("Invalid topic ids or count.")
        domain_ids = {domain["id"] for domain in data["domains"]}
        if len(domain_ids) != len(data["domains"]) or len(domain_ids) != data["domain_count"]:
            raise ValueError("Invalid domains.")
        expected = set(vocabulary)
        aliases: dict[str, set[str]] = {}
        for topic in topics.values():
            if topic["domain_id"] not in domain_ids:
                raise ValueError("Unknown topic domain.")
            words = topic["word_probabilities"]
            if set(words) != expected:
                raise ValueError("Every topic must use the same vocabulary.")
            for probabilities in (words.values(), [item["probability"] for item in topic["keywords"]]):
                values = list(probabilities)
                if any(not isinstance(p, (int, float)) or not math.isfinite(p) or p <= 0 for p in values):
                    raise ValueError("Probabilities must be finite and positive.")
                if not math.isclose(math.fsum(values), 1.0, rel_tol=0.0, abs_tol=1e-10):
                    raise ValueError("Each probability distribution must sum to one.")
            for alias in [topic["id"], topic["label"], topic["label_zh"], *topic["aliases"]]:
                aliases.setdefault(normalized(alias), set()).add(topic["id"])
        self.data = data
        self.topics = topics
        self.aliases = aliases

    @classmethod
    def load(cls, path: Path = DEFAULT_CATALOG) -> TopicCatalog:
        return cls(_read_json(Path(path)))

    def get(self, topic: str) -> dict[str, Any]:
        if topic in self.topics:
            return self.topics[topic]
        matches = self.aliases.get(normalized(topic), set())
        if not matches:
            raise KeyError(f"Unknown topic: {topic}")
        if len(matches) > 1:
            raise ValueError(f"Ambiguous topic alias {topic!r}: {sorted(matches)}")
        return self.topics[next(iter(matches))]

    def word_probability(self, topic: str, word: str) -> float:
        """Single vocabulary token only; unknown/stopword tokens have probability zero."""
        token = normalized(word)
        parsed = tokenize(token)
        if parsed and parsed != [token]:
            raise ValueError("Use one token; phrases have a separate keyword distribution.")
        return self.get(topic)["word_probabilities"].get(token, 0.0)

    def top_words(self, topic: str, limit: int = 12) -> list[dict[str, Any]]:
        if limit < 1:
            raise ValueError("limit must be positive.")
        words = self.get(topic)["word_probabilities"]
        return [{"word": word, "probability": probability}
                for word, probability in sorted(words.items(), key=lambda item: (-item[1], item[0]))[:limit]]


def summarize_catalog(catalog: dict[str, Any], top: int = 8) -> dict[str, Any]:
    loaded = TopicCatalog(catalog)
    return {
        "model_kind": catalog["model_kind"], "fitted_to_corpus": False,
        "topic_count": catalog["topic_count"], "vocabulary_size": catalog["vocabulary_size"],
        "domains": [{**domain, "topics": [
            {"id": topic["id"], "label": topic["label"], "label_zh": topic["label_zh"],
             "keyword_count": len(topic["keywords"]), "top_words": loaded.top_words(topic["id"], top)}
            for topic in catalog["topics"] if topic["domain_id"] == domain["id"]
        ]} for domain in catalog["domains"]],
    }


def main() -> None:
    # Emit the same UTF-8 JSON as the files, including when Windows redirects
    # stdout to a pipe with a legacy locale encoding.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="List domains and fine topics.")
    show = actions.add_parser("show", help="Inspect topic keywords and top word probabilities.")
    show.add_argument("topic", help="Topic id, English label, Chinese label or exact alias.")
    show.add_argument("--top", type=int, default=12)
    show.add_argument("--all-words", action="store_true", help="Include the complete normalized word distribution.")
    probability = actions.add_parser("probability", help="Print P(single word | topic).")
    probability.add_argument("topic")
    probability.add_argument("word")
    args = parser.parse_args()
    try:
        catalog = TopicCatalog.load(args.catalog)
        if args.action == "list":
            result = {"domains": catalog.data["domains"], "topics": [
                {key: topic[key] for key in ("id", "label", "label_zh", "domain_id")}
                for topic in catalog.topics.values()
            ]}
        elif args.action == "probability":
            result = {"topic": catalog.get(args.topic)["id"], "word": normalized(args.word),
                      "probability": catalog.word_probability(args.topic, args.word)}
        else:
            topic = catalog.get(args.topic)
            result = {key: value for key, value in topic.items() if key != "word_probabilities"}
            result.update(top_words=catalog.top_words(args.topic, args.top),
                          word_probability_sum=math.fsum(topic["word_probabilities"].values()),
                          keyword_probability_sum=math.fsum(item["probability"] for item in topic["keywords"]))
            if args.all_words:
                result["word_probabilities"] = topic["word_probabilities"]
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, KeyError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()

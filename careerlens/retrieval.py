"""Local BM25, topic recall, and profile-based opportunity ranking."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .topics import ROOT, STOPWORDS, TopicCatalog, normalized

CORPUS = ROOT / "data" / "social_opportunities_2026-12-05"
GEOGRAPHY = ROOT / "data" / "geography" / "country_regions.json"
PULL_MODES = ("bm25", "hybrid", "personalized")
PUSH_MODES = ("generic", "personalized")
TYPE_ALIASES = {
    "internship": ("internship", "internships", "intern", "interns", "实习", "暑期实习"),
    "research_internship": ("research internship", "research internships", "research intern", "研究实习", "科研实习"),
    "early_talent_program": ("early talent program", "early talent programme", "early careers program", "学生发展项目", "人才发展项目"),
    "graduate_development_program": (
        "graduate development program", "graduate development programme", "graduate programs",
        "graduate program", "graduate programme", "graduate schemes", "graduate scheme",
        "毕业生培养项目", "毕业生项目", "应届生项目", "管培项目", "管培生", "毕业生计划",
    ),
}
COUNTRY_ALIASES = {
    "US": ("USA", "U.S.", "U.S.A.", "United States of America", "美国", "美國"),
    "GB": ("UK", "U.K.", "Great Britain", "英国", "英國"),
    "SG": ("新加坡",), "CN": ("中国", "中國", "Mainland China"),
    "HK": ("香港",), "TW": ("台湾", "臺灣", "台灣"), "MO": ("澳门", "澳門"),
    "CA": ("加拿大",), "AU": ("澳大利亚", "澳洲"), "NZ": ("新西兰",),
    "JP": ("日本",), "KR": ("韩国", "南韩"), "IN": ("印度",),
    "DE": ("德国",), "FR": ("法国",), "IT": ("意大利",), "ES": ("西班牙",),
    "NL": ("荷兰",), "CH": ("瑞士",), "IE": ("爱尔兰",), "SE": ("瑞典",),
    "VN": ("越南", "Vietnam"), "ID": ("印度尼西亚", "印尼"), "MY": ("马来西亚",),
    "TH": ("泰国",), "PH": ("菲律宾",), "AE": ("阿联酋", "UAE"),
    "BR": ("巴西",), "MX": ("墨西哥",), "ZA": ("南非",),
}
REGION_ALIASES = {
    "Southeast Asia": ("South East Asia", "South-East Asia", "东南亚", "東南亞"),
    "East Asia": ("东亚", "東亞"), "South Asia": ("南亚", "南亞"),
    "Central Asia": ("中亚",), "Western Asia": ("西亚",), "Middle East": ("中东",),
    "North America": ("北美", "北美洲"), "South America": ("南美", "南美洲"),
    "Central America": ("中美洲",), "Caribbean": ("加勒比",),
    "Central Europe": ("中欧",), "Eastern Europe": ("东欧",), "Western Europe": ("西欧",),
    "Northern Europe": ("北欧",), "Southern Europe": ("南欧",),
    "Northern Africa": ("北非",), "Eastern Africa": ("东非",), "Middle Africa": ("中非",),
    "Southern Africa": ("非洲南部",), "Western Africa": ("西非",),
    "Australia and New Zealand": ("澳大利亚和新西兰",),
    "Antarctica": ("南极洲",), "Melanesia": ("美拉尼西亚",),
    "Micronesia": ("密克罗尼西亚",), "Polynesia": ("波利尼西亚",),
}
TOPIC_ALIASES = {
    "networking": ("网络", "網路", "網絡"),
    "digital_marketing": ("marketing", "市场营销", "市场实习", "市场", "營銷", "营销"),
}
TOKEN = re.compile(r"(?<![a-z0-9_+#])(?:c\+\+|c#|\.net|[a-z0-9]+(?:[.&/][a-z0-9]+)*)(?![a-z0-9_+#])|[\u3400-\u9fff]+")
QUERY_FILLER = re.compile(r"(?:请帮我找|帮我找|寻找|查找|搜索|招聘信息|机会|岗位|职位|的|在|和|或)")
QUERY_COUNTRY_CODES = re.compile(r"(?<![A-Za-z0-9_])(?:US|GB|SG|CA|AU|NZ|CN|HK|TW|JP|KR|DE|FR)(?![A-Za-z0-9_])")


def tokenize(text: str) -> list[str]:
    return [term for term in TOKEN.findall(normalized(text)) if term not in STOPWORDS]


def alias_pattern(values, flags=0) -> re.Pattern:
    alternatives = []
    for value in sorted(values, key=lambda value: (-len(value), value)):
        left = r"(?<![a-z0-9_+#])" if value[0].isascii() else ""
        right = r"(?![a-z0-9_+#])" if value[-1].isascii() else ""
        alternatives.append(left + re.escape(value) + right)
    return re.compile("|".join(alternatives) or r"(?!)", flags)


def by_id(path: Path) -> dict:
    records = {}
    with path.open(encoding="utf-8") as source:
        for line in source:
            if not line.strip():
                continue
            record = json.loads(line)
            doc_id = record["doc_id"]
            if doc_id in records:
                raise ValueError(f"Duplicate doc_id {doc_id} in {path.name}")
            records[doc_id] = record
    return records


def unit_vector(scores: dict) -> dict:
    norm = math.sqrt(sum(score * score for score in scores.values()))
    return {topic: score / norm for topic, score in scores.items() if score} if norm else {}


@dataclass(frozen=True)
class Filters:
    countries: frozenset[str] = frozenset()
    regions: frozenset[str] = frozenset()
    types: frozenset[str] = frozenset()
    companies: frozenset[str] = frozenset()

    def as_dict(self) -> dict:
        return {
            "country_codes": sorted(self.countries),
            "regions": sorted(self.regions),
            "opportunity_types": sorted(self.types),
            "companies": sorted(self.companies),
        }


class OpportunityIndex:
    def __init__(self, raw: dict, analysis: dict, catalog: TopicCatalog, countries: dict):
        if raw.keys() != analysis.keys():
            raise ValueError("Opportunity and topic files must contain the same doc_ids")
        self.documents = {}
        self.regions = {item["region"] for item in countries.values()}
        self.types = defaultdict(set)
        self.company_docs = defaultdict(set)
        self.company_names = {}
        self.country_docs = defaultdict(set)
        self.region_docs = defaultdict(set)
        self.topic_postings = defaultdict(dict)
        self.postings = defaultdict(dict)
        self.doc_lengths = {}
        for doc_id in sorted(raw):
            source, scored = raw[doc_id], analysis[doc_id]
            document = {**source, **{field: scored[field] for field in (
                "opportunity_type", "country_codes", "locations", "summary",
            )}, "doc_id": doc_id, "topic_scores": scored.get("topic_scores") or {}}
            self.documents[doc_id] = document
            self.types[document["opportunity_type"]].add(doc_id)
            if document.get("company"):
                company = normalized(document["company"])
                self.company_docs[company].add(doc_id)
                self.company_names[company] = document["company"]
            for code in document["country_codes"]:
                self.country_docs[code].add(doc_id)
                if code in countries:
                    self.region_docs[countries[code]["region"]].add(doc_id)
            for location in document["locations"]:
                if location["region"] in self.regions:
                    self.region_docs[location["region"]].add(doc_id)
            for topic, score in unit_vector(document["topic_scores"]).items():
                self.topic_postings[topic][doc_id] = score

            content = document["content"] or ""
            content_tokens = tokenize(content)
            for field in ("title", "company"):
                metadata = document.get(field) or ""
                if normalized(metadata) not in normalized(content):
                    content_tokens.extend(tokenize(metadata))
            self.doc_lengths[doc_id] = len(content_tokens)
            for term, frequency in Counter(content_tokens).items():
                self.postings[term][doc_id] = frequency
        self.average_length = sum(self.doc_lengths.values()) / max(1, len(raw)) or 1
        self.idf = {
            term: math.log1p((len(raw) - len(postings) + 0.5) / (len(postings) + 0.5))
            for term, postings in self.postings.items()
        }
        self.catalog = catalog
        self.countries = countries
        self.locations = {}
        for code, item in countries.items():
            for alias in (item["country"], *COUNTRY_ALIASES.get(code, ())):
                self.locations[normalized(alias)] = ("country", code)
        for region in sorted(self.regions):
            for alias in (region, *REGION_ALIASES.get(region, ())):
                self.locations[normalized(alias)] = ("region", region)
        self.location_pattern = alias_pattern(self.locations)
        self.type_names = {normalized(alias): kind for kind, aliases in TYPE_ALIASES.items() for alias in aliases}
        self.type_pattern = alias_pattern(self.type_names)
        self.topic_names = defaultdict(set)
        for topic, spec in catalog.topics.items():
            for alias in (topic.replace("_", " "), spec["label"], spec["label_zh"],
                          *spec["aliases"], *TOPIC_ALIASES.get(topic, ())):
                self.topic_names[normalized(alias)].add(topic)
        self.topic_pattern = alias_pattern(self.topic_names)
        ambiguous_companies = {"enterprise", "target", "unknown", "undisclosed", "confidential", "none"}
        searchable_companies = (
            company for company in self.company_names
            if len(company) >= 2 and company not in ambiguous_companies
            and company not in self.topic_names and company not in self.locations
            and company not in self.type_names
        )
        self.company_pattern = alias_pattern(searchable_companies, re.IGNORECASE)

    @classmethod
    def load(cls, corpus: Path = CORPUS) -> OpportunityIndex:
        countries = json.loads(GEOGRAPHY.read_text(encoding="utf-8"))["countries"]
        return cls(by_id(corpus / "opportunities.jsonl"), by_id(corpus / "opportunity_topics.jsonl"),
                   TopicCatalog.load(), countries)

    def _extract_locations(self, text: str, *, preference: bool = False) -> tuple[set, set, str, bool]:
        countries, regions = set(), set()
        stripped = text.strip()
        if preference and stripped.upper() in self.countries:
            return {stripped.upper()}, regions, "", True
        # Unambiguous uppercase country-code shortcuts in running queries. Full
        # country names and localized aliases work without a capitalization rule.
        def remove_code(match: re.Match) -> str:
            if match[0] not in self.countries:
                return match[0]
            countries.add(match[0])
            return " "

        text = normalized(QUERY_COUNTRY_CODES.sub(remove_code, text))

        def remove_place(match: re.Match) -> str:
            kind, value = self.locations[match[0]]
            (countries if kind == "country" else regions).add(value)
            return " "

        remaining = self.location_pattern.sub(remove_place, text)
        return countries, regions, remaining, bool(countries or regions)

    def topic_scores(self, text: str, weight: int = 1) -> dict[str, int]:
        return {
            topic: weight
            for match in self.topic_pattern.finditer(normalized(text))
            for topic in sorted(self.topic_names[match[0]])
        }

    def profile_context(self, profile: dict | None) -> dict:
        if profile is None:
            profile = {}
        if not isinstance(profile, dict):
            raise ValueError("The profile must be a JSON object.")
        preferences = profile.get("preferences", {})
        if not isinstance(preferences, dict):
            raise ValueError("Profile preferences must be a JSON object.")

        def strings(source: dict, field: str) -> list[str]:
            values = source.get(field, [])
            if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
                raise ValueError(f"{field} must be an array of strings.")
            return values

        if "topic_scores" in profile:
            scores = profile["topic_scores"]
            if not isinstance(scores, dict) or any(
                key not in self.catalog.topics or type(value) is not int or value not in range(4)
                for key, value in scores.items()
            ):
                raise ValueError("topic_scores must use catalog topic IDs with integer scores from 0 to 3.")
            scores = {key: value for key, value in scores.items() if value}
        else:
            scores = {}
            for field, source, weight in (("interests", profile, 3), ("target_roles", preferences, 2)):
                for text in strings(source, field):
                    for topic in self.topic_scores(text, weight):
                        scores[topic] = max(scores.get(topic, 0), weight)
        return {
            "topic_scores": scores,
            "preferences": {
                "locations": strings(preferences, "locations"),
                "opportunity_types": strings(preferences, "opportunity_types"),
            },
        }

    def parse_query(self, query: str) -> tuple[Filters, dict, list[str]]:
        # Keep original case for country codes after matching company aliases.
        company_text = " ".join(unicodedata.normalize("NFKC", query).split())
        companies = set()

        def remove_company(match: re.Match) -> str:
            name = self.company_names.get(normalized(match[0]))
            if name is None:
                return match[0]
            companies.add(name)
            return " "

        company_text = self.company_pattern.sub(remove_company, company_text)
        countries, regions, text, _ = self._extract_locations(company_text)
        types = set()

        def remove_type(match: re.Match) -> str:
            types.add(self.type_names[match[0]])
            return " "

        # Internal identifiers are also accepted as exact attribute names.
        text = self.type_pattern.sub(remove_type, text.replace("_", " "))
        topics = self.topic_scores(text)
        terms = tokenize(QUERY_FILLER.sub(" ", text))
        terms = [term for term in terms if term not in {"job", "jobs", "role", "roles", "opportunities", "find", "search"}]
        return Filters(frozenset(countries), frozenset(regions), frozenset(types), frozenset(companies)), topics, terms

    def _eligible(self, filters: Filters) -> set[str]:
        docs = set(self.documents)
        if filters.countries or filters.regions:
            places = set().union(*(self.country_docs.get(code, set()) for code in filters.countries),
                                 *(self.region_docs.get(region, set()) for region in filters.regions))
            docs &= places
        if filters.types:
            docs &= set().union(*(self.types.get(kind, set()) for kind in filters.types))
        if filters.companies:
            docs &= set().union(*(self.company_docs[normalized(name)] for name in filters.companies))
        return docs

    def _bm25(self, terms: list[str], eligible: set) -> dict:
        scores = defaultdict(float)
        for term in dict.fromkeys(terms):
            for doc_id, frequency in self.postings.get(term, {}).items():
                if doc_id in eligible:
                    length_ratio = self.doc_lengths[doc_id] / self.average_length
                    scores[doc_id] += self.idf[term] * (2.2 * frequency) / (frequency + 1.2 * (0.25 + 0.75 * length_ratio))
        return scores

    def _cosine(self, vector: dict, eligible: set) -> dict:
        scores = defaultdict(float)
        for topic, weight in unit_vector(vector).items():
            for doc_id, score in self.topic_postings.get(topic, {}).items():
                if doc_id in eligible:
                    scores[doc_id] += weight * score
        return scores

    @staticmethod
    def _rank(scores: dict) -> list[str]:
        return sorted(scores, key=lambda doc_id: (-scores[doc_id], doc_id))

    def _response(self, ids: list, top_k: int, filters: Filters, **details) -> dict:
        if type(top_k) is not int or top_k < 1:
            raise ValueError("top_k must be a positive integer.")
        fields = ("doc_id", "title", "company", "locations", "country_codes", "opportunity_type", "summary", "source_url")
        return {
            "results": [{field: self.documents[doc_id].get(field) for field in fields} for doc_id in ids[:top_k]],
            "total": len(ids), "filters": filters.as_dict(), **details,
        }

    def search(self, query: str, profile: dict | None = None, top_k: int = 20, *, mode: str = "personalized") -> dict:
        if not isinstance(query, str) or not query.strip() or len(query) > 500:
            raise ValueError("Enter a search query of 1 to 500 characters.")
        if mode not in PULL_MODES:
            raise ValueError("Unknown search mode.")
        filters, topics, terms = self.parse_query(query)
        eligible = self._eligible(filters)
        bm25 = self._bm25(terms, eligible)
        if not (terms or topics):
            ids = sorted(eligible) if filters != Filters() else []
        elif mode == "bm25":
            ids = self._rank(bm25)
        else:
            topic = self._cosine(topics, eligible)
            scores = defaultdict(float)
            for weight, channel in ((1, bm25), (0.85, topic)):
                for rank, doc_id in enumerate(self._rank(channel), 1):
                    scores[doc_id] += weight * 61 / (60 + rank)
            if mode == "personalized" and scores:
                context = self.profile_context(profile)
                for doc_id, value in self._cosine(context["topic_scores"], set(scores)).items():
                    scores[doc_id] += 0.05 * value
            ids = self._rank(scores)
        return self._response(ids, top_k, filters, query_topics=topics, mode=mode)

    def recommend(self, profile: dict | None, top_k: int = 20, *, mode: str = "personalized") -> dict:
        if mode not in PUSH_MODES:
            raise ValueError("Unknown recommendation mode.")
        context = self.profile_context(profile)
        countries, regions, unresolved = set(), set(), []
        for text in context["preferences"]["locations"]:
            codes, areas, _, recognized = self._extract_locations(text, preference=True)
            countries.update(codes)
            regions.update(areas)
            if not recognized:
                unresolved.append(text)
        types = context["preferences"]["opportunity_types"]
        filters = Filters(frozenset(countries), frozenset(regions), frozenset(types))
        eligible = self._eligible(filters) if not unresolved else set()
        reason = "unrecognized_location" if unresolved else None
        scores = context["topic_scores"]
        if mode == "generic":
            ids = sorted(eligible)
        elif not scores:
            ids = []
            reason = reason or "empty_profile"
        else:
            ids = self._rank(self._cosine(scores, eligible))
            if not ids:
                reason = reason or "no_topic_match"
        return self._response(ids, top_k, filters, mode=mode, reason=reason, unresolved_locations=unresolved)


@lru_cache(maxsize=1)
def default_index() -> OpportunityIndex:
    return OpportunityIndex.load()


def search(query: str, profile: dict | None = None, top_k: int = 20, *, mode: str = "personalized") -> dict:
    return default_index().search(query, profile, top_k, mode=mode)


def recommend(profile: dict | None, top_k: int = 20, *, mode: str = "personalized") -> dict:
    return default_index().recommend(profile, top_k, mode=mode)

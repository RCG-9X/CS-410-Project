"""Pool cases for relevance judging, then compare CareerLens rankers at fixed cutoffs."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import mean

from careerlens.retrieval import CORPUS, GEOGRAPHY, PULL_MODES, PUSH_MODES, OpportunityIndex
from careerlens.topics import DEFAULT_CATALOG, ROOT

DEFAULT_CASES = ROOT / "examples" / "retrieval_evaluation_cases.json"


def metrics(ranked: list[str], grades: dict[str, int], k: int) -> dict:
    def dcg(values) -> float:
        return sum((2 ** grade - 1) / math.log2(rank + 1) for rank, grade in enumerate(values, 1))

    top = [grades[doc_id] for doc_id in ranked[:k]]
    ideal = dcg(sorted(grades.values(), reverse=True)[:k])
    return {"precision": sum(grade > 0 for grade in top) / k, "ndcg": dcg(top) / ideal if ideal else 0.0}


def load_cases(path: Path) -> list[dict]:
    cases = json.loads(path.read_text(encoding="utf-8"))
    ids = set()
    if not isinstance(cases, list) or not cases:
        raise ValueError("Cases must be a nonempty JSON array.")
    for case in cases:
        if (not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"]
                or case["id"] in ids or case.get("task") not in ("pull", "push")
                or not isinstance(case.get("needs"), str) or not isinstance(case.get("profile"), dict)):
            raise ValueError(f"Invalid or duplicate evaluation case: {case}")
        ids.add(case["id"])
    return cases


def runs(index: OpportunityIndex, case: dict, k: int) -> dict[str, list[str]]:
    rankings = {}
    filters = []
    task = case["task"]
    for mode in PULL_MODES if task == "pull" else PUSH_MODES:
        if task == "pull":
            result = index.search(case.get("query"), case["profile"], k, mode=mode)
        else:
            result = index.recommend(case["profile"], k, mode=mode)
        rankings[mode] = [item["doc_id"] for item in result["results"]]
        filters.append(result["filters"])
    if any(value != filters[0] for value in filters):
        raise ValueError(f"Rankers disagree on filters for {case['id']}.")
    return rankings


def text_fingerprint(path: Path) -> str:
    # Git can check out the same text with LF or CRLF on different machines.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def fingerprint(corpus: Path) -> dict:
    files = (corpus / "opportunities.jsonl", corpus / "opportunity_topics.jsonl", DEFAULT_CATALOG, GEOGRAPHY)
    return {path.name: text_fingerprint(path) for path in files}


def ranker_fingerprint() -> str:
    return text_fingerprint(ROOT / "careerlens" / "retrieval.py")


def make_pool(index: OpportunityIndex, cases: list[dict], k: int, corpus: Path) -> dict:
    pooled = []
    for case in cases:
        rankings = runs(index, case, k)
        ids = {doc_id for ranking in rankings.values() for doc_id in ranking}
        # Present richer raw source evidence first, hiding systems, ranks and topic scores.
        ids = sorted(ids, key=lambda doc_id: (-len(index.documents[doc_id]["content"]), doc_id))
        cards = [
            {**{field: index.documents[doc_id].get(field) for field in (
                "doc_id", "title", "company", "content", "source_url", "content_type",
            )}, "grade": None}
            for doc_id in ids
        ]
        pooled.append({"case": case, "documents": cards})
    return {"cutoff": k, "corpus_sha256": fingerprint(corpus), "ranker_sha256": ranker_fingerprint(), "cases": pooled}


def score_pool(index: OpportunityIndex, cases: list[dict], pool: dict, ks: list[int], corpus: Path) -> dict:
    if pool["corpus_sha256"] != fingerprint(corpus):
        raise ValueError("Judgments refer to a different corpus, topic catalog, or geography table.")
    if pool["ranker_sha256"] != ranker_fingerprint():
        raise ValueError("Judgments refer to a different retrieval implementation.")
    if max(ks) > pool["cutoff"]:
        raise ValueError("Requested cutoff exceeds the judged pool cutoff.")
    if [entry["case"] for entry in pool["cases"]] != cases:
        raise ValueError("Judged cases differ from the fixed cases file.")
    per_case = {}
    aggregates = {}
    for entry in pool["cases"]:
        case = entry["case"]
        rankings = runs(index, case, pool["cutoff"])
        grades = {}
        for item in entry["documents"]:
            doc_id, grade = item["doc_id"], item["grade"]
            if type(grade) is not int or grade not in range(4):
                raise ValueError(f"Missing or invalid relevance grade for {case['id']} / {doc_id}.")
            if doc_id in grades or doc_id not in index.documents:
                raise ValueError(f"Duplicate or unknown judgment for {case['id']} / {doc_id}.")
            grades[doc_id] = grade
        expected = {doc_id for ranking in rankings.values() for doc_id in ranking}
        if expected != grades.keys():
            raise ValueError(f"Judgment pool membership changed for {case['id']}. Regenerate the pool.")
        if not expected:
            raise ValueError(f"Case {case['id']} has no candidates to judge.")
        values = {
            mode: {f"@{k}": metrics(ranking, grades, k) for k in ks}
            for mode, ranking in rankings.items()
        }
        per_case[case["id"]] = {"task": case["task"], "judged": len(grades), "metrics": values}
        aggregates.setdefault(case["task"], []).append(values)
    summary = {
        task: {
            mode: {f"@{k}": {
                metric: mean(result[mode][f"@{k}"][metric] for result in results)
                for metric in ("precision", "ndcg")
            } for k in ks}
            for mode in results[0]
        } for task, results in aggregates.items()
    }
    return {"corpus_sha256": pool["corpus_sha256"], "ranker_sha256": pool["ranker_sha256"],
            "judgment_provenance": pool.get("judgment_provenance", {"method": "unspecified"}),
            "macro_average": summary, "per_case": per_case}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    actions = parser.add_subparsers(dest="action", required=True)
    pool = actions.add_parser("pool", help="Export source evidence for human labeling.")
    pool.add_argument("--output", type=Path, required=True)
    pool.add_argument("--pool-k", type=int, default=5)
    score = actions.add_parser("score", help="Score a completed relevance judgment pool.")
    score.add_argument("--judgments", type=Path, required=True)
    score.add_argument("--k", type=int, nargs="+", default=[3, 5])
    score.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if (args.action == "pool" and args.pool_k < 1) or (args.action == "score" and min(args.k) < 1):
            raise ValueError("Cutoffs must be positive.")
        cases = load_cases(args.cases)
        index = OpportunityIndex.load(args.corpus)
        result = (make_pool(index, cases, args.pool_k, args.corpus) if args.action == "pool"
                  else score_pool(index, cases, json.loads(args.judgments.read_text(encoding="utf-8")),
                                  sorted(set(args.k)), args.corpus))
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        else:
            print(json.dumps(result, indent=2))
    except (KeyError, TypeError, OSError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()

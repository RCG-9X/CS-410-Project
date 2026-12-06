"""Export the manually source-checked CareerLens seed corpus. Standard library only."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
AS_OF = date(2026, 11, 20)
OUT = ROOT / "data" / "career_opportunities_2026-11-20"
SOURCE = ROOT / "data" / "curation" / "opportunities_2026-11-20.json"


def main() -> None:
    records = json.loads(SOURCE.read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    seen_ids: set[str] = set()
    seen_opportunities: set[tuple] = set()
    for row in records:
        assert row["doc_id"] not in seen_ids, row["doc_id"]
        seen_ids.add(row["doc_id"])
        key = (row["company"], row["title"], tuple(row["locations"]))
        assert key not in seen_opportunities, key
        seen_opportunities.add(key)
        assert row["summary"] and row["eligibility"]
        assert len(row["summary"].split()) < 100, row["doc_id"]
        for url in [row["source_url"], *[s["url"] for s in row["supporting_sources"]]]:
            parsed = urlparse(url)
            assert parsed.scheme == "https" and parsed.netloc, url
        for name in ("published_date", "application_open_date", "application_deadline", "recency_date"):
            if row[name] is not None:
                date.fromisoformat(row[name])
        if row["recency_date"]:
            assert AS_OF - timedelta(days=90) <= date.fromisoformat(row["recency_date"]) <= AS_OF
        if row["application_status"] == "deadline_passed":
            assert date.fromisoformat(row["application_deadline"]) < AS_OF
        if row["application_status"] == "deadline_today":
            assert row["application_deadline"] == AS_OF.isoformat()
        row["collected_date"] = AS_OF.isoformat()
        row["collection_timezone"] = "America/Chicago"
        row["language"] = "en"
        row["content_type"] = "curated_paraphrase_not_original_post"
        row["parent_source_id"] = "SRC-" + hashlib.sha256(row["source_url"].encode()).hexdigest()[:12]
        parts = [
            row["title"], row["company"], ", ".join(row["locations"]),
            row["summary"], "Skills mentioned: " + ", ".join(row["skills_explicit"])
            if row["skills_explicit"] else "",
            "Eligibility: " + row["eligibility"],
            "Work authorization: " + row["work_authorization"] if row["work_authorization"] else "",
            "Programme timing: " + row["program_period"],
        ]
        row["content"] = "\n".join(p for p in parts if p)
        row["content_sha256"] = hashlib.sha256(row["content"].encode("utf-8")).hexdigest()

    (OUT / "opportunities.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8"
    )
    (OUT / "opportunities.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    columns = list(records[0])
    columns += sorted(set().union(*(r.keys() for r in records)) - set(columns))
    with (OUT / "opportunities.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in records:
            writer.writerow({
                k: json.dumps(row.get(k), ensure_ascii=False)
                if isinstance(row.get(k), (list, dict)) else row.get(k)
                for k in columns
            })

    manifest = {
        "dataset_name": "CareerLens curated opportunity seed corpus",
        "as_of_date": AS_OF.isoformat(),
        "timezone": "America/Chicago",
        "recent_window_start_inclusive": (AS_OF - timedelta(days=90)).isoformat(),
        "record_unit": "One opportunity; not necessarily one independent source document",
        "record_count": len(records),
        "company_count": len({r["company"] for r in records}),
        "companies": sorted({r["company"] for r in records}),
        "unique_primary_source_count": len({r["source_url"] for r in records}),
        "records_with_exact_official_publication_date": sum(r["date_evidence_type"] == "official_publication_date" for r in records),
        "records_with_any_dated_recent_evidence": sum(r["recency_date"] is not None for r in records),
        "records_with_relative_recent_evidence": sum(r["recency_status"] == "relative_recent" for r in records),
        "records_without_verified_publication_recency": [r["doc_id"] for r in records if r["recency_status"] == "publication_unverified"],
        "companies_with_dated_or_relative_recent_evidence": len({r["company"] for r in records if r["recency_status"] != "publication_unverified"}),
        "by_primary_platform": dict(Counter(r["source_platform"] for r in records)),
        "by_opportunity_type": dict(Counter(r["opportunity_type"] for r in records)),
        "by_application_status": dict(Counter(r["application_status"] for r in records)),
        "by_source_access": dict(Counter(r["source_access"] for r in records)),
        "country_counts": dict(Counter(c for r in records for c in r["country_codes"])),
        "locations_unknown": [r["doc_id"] for r in records if not r["locations"]],
        "deduplication": "Unique company/title/location tuples. HSBC summer and graduate opportunities share a parent_source_id.",
        "content_method": "Assistant-curated English paraphrases of observed sources, with short Chinese summaries. Not full scraped job descriptions. No synthetic vacancies.",
        "role_family_method": "Manually assigned descriptive categories, not employer-provided labels.",
        "publication_date_policy": "Publication, application opening, deadline and collection dates remain separate. Relative crawl labels are never converted to exact publication dates.",
        "open_status_policy": "listed means a readable description/application link or instructions were observed. It does not guarantee successful application or continued availability.",
        "platform_search_coverage": [
            {"platform": "company career websites and employer ATS", "outcome": "Collected; dynamic ATS content sometimes required indexed text or a secondary mirror."},
            {"platform": "LinkedIn", "outcome": "Two readable public sources included; no signed-in or automated account access."},
            {"platform": "X/Twitter", "outcome": "Searched public index; no qualifying recent company opportunity verified. Zero included records."},
            {"platform": "Instagram", "outcome": "Searched public index; no qualifying recent company opportunity verified. Zero included records."},
            {"platform": "university career site", "outcome": "One HSBC-branded flyer provides two opportunities; publication date unverified."},
        ],
        "representative_search_queries": [
            "2027 summer internship November 2026 software company",
            "2027 internship Singapore 2026 applications careers",
            "site:linkedin.com/posts 2027 internship November",
            "site:instagram.com/p/ 2027 internship applications",
            "site:x.com 2027 internship applications",
            "site:instagram.com internship hiring November 2026",
            "site:x.com internship hiring November 2026",
        ],
        "excluded_examples": [
            {"url": "https://www.google.com/about/careers/applications/jobs/results/115691171337904838-forward-deployed-engineer-intern-2027", "reason": "Opening the indexed result led to a job-not-found page."},
            {"url": "https://jobs.gsk.com/us/en/job/451563/Register-Your-Interest-May-June-July-to-December-2027-Internship-Singapore", "reason": "Official page reported filled; insufficient current job body for an indexed-only corpus record."},
            {"url": "https://careers.adobe.com/us/en/job/R173319", "reason": "Official page reported filled."},
            {"url": "https://careers.gevernova.com/ge-vernova-internship-2027-project-management-office/job/R5059079", "reason": "Opening the result returned 404."},
        ],
        "limitations": [
            "Small manually curated development corpus; not a representative platform sample or evaluation benchmark.",
            "18 opportunities are derived from 17 primary source documents; use parent_source_id to group shared announcements.",
            "Two HSBC records have no verified publication date; a dated upload path alone does not establish publication.",
            "Some dates rely on explicitly marked secondary reports or indexed official results.",
            "NVIDIA is closed, The Hartford's stated deadline has passed, and Nordex's deadline is the collection date.",
            "Dyson's initial posting versus repost date is unresolved and its live ATS text could not be read.",
            "No click data, resumes, relevance labels or personalized ranking results are included.",
        ],
    }
    (OUT / "collection_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {k: manifest[k] for k in ("record_count", "company_count", "unique_primary_source_count", "records_with_any_dated_recent_evidence", "records_with_relative_recent_evidence", "by_primary_platform", "by_application_status")}
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

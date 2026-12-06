"""Build the CareerLens social corpus or fetch raw candidates from authorized APIs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = ("linkedin", "instagram", "x")
HOSTS = {"linkedin": ("linkedin.com",), "instagram": ("instagram.com",), "x": ("x.com", "twitter.com")}
INTERNSHIP = re.compile(r"\b(?:intern(?:s|ship|ships)?|co[\s-]?op|werkstudent|summer (?:analyst|associate))\b", re.I)
PROGRAM = re.compile(
    r"\b(?:apprentic(?:e|es|eship)|graduate (?:program(?:me)?|scheme|rotation|development|trainee)|"
    r"early careers? (?:program(?:me)?|track)|management (?:associate|trainee)|student program(?:me)?)\b", re.I
)
RECRUITING = re.compile(r"\b(?:appl(?:y|ying|ications?)|hiring|recruiting|opportunit(?:y|ies)|openings?)\b", re.I)
HANDLE = re.compile(r"[A-Za-z0-9_]{1,15}")
IG_HANDLE = re.compile(r"[A-Za-z0-9_.]{1,30}")
RELATIVE = re.compile(r"(\d+) (minutes?|hours?|days?|weeks?|months?) ago")
LOCATION_ALIASES = {"singapore singapore": "singapore"}


def read_rows(paths: list[Path]):
    for path in paths:
        with path.open(encoding="utf-8-sig") as stream:
            for number, line in enumerate(stream, 1):
                if line.strip():
                    try:
                        row = json.loads(line)
                    except ValueError:
                        raise ValueError(f"Invalid JSON in {path}, line {number}") from None
                    if not isinstance(row, dict):
                        raise ValueError(f"Expected an object in {path}, line {number}")
                    yield row


def months_before(day: date, months: int) -> date:
    from calendar import monthrange

    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def relative_days_upper(label: str) -> int | None:
    if label in ("today", "yesterday", "last week"):
        return {"today": 1, "yesterday": 2, "last week": 14}[label]
    match = RELATIVE.fullmatch(label)
    if not match:
        return None
    unit_days = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 31}
    days = unit_days[match[2].rstrip("s")]
    return (int(match[1]) + 1) * days if days else 1


def canonical_url(url: str, platform: str) -> tuple[str, str] | None:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if parsed.scheme != "https" or parsed.username or parsed.password:
        return None
    if not any(host == allowed or host.endswith("." + allowed) for allowed in HOSTS[platform]):
        return None
    patterns = {
        "linkedin": r"/(?:jobs/view/(?:[^/]*-)?(\d+)|posts/([^/]+))/?",
        "instagram": r"/(?:p|reel|tv)/([A-Za-z0-9_-]+)/?",
        "x": r"/(?:[A-Za-z0-9_]+|i/web)/status/(\d+)/?",
    }
    match = re.fullmatch(patterns[platform], parsed.path)
    if not match:
        return None
    return f"https://{host}{parsed.path.rstrip('/')}", next(x for x in match.groups() if x)


def normalized_key(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def normalize(row: dict, as_of: date, start: date) -> tuple[dict | None, str]:
    if row.get("review_status") == "pending":
        return None, "pending_review"
    platform = row.get("source_platform")
    if platform not in PLATFORMS:
        return None, "unsupported_platform"
    source = canonical_url(row.get("source_url", ""), platform)
    if source is None:
        return None, "invalid_source_url"
    url, source_id = source
    title = (row.get("title") or "").strip()
    company = (row.get("company") or "").strip()
    if not title or not company:
        return None, "missing_title_or_company"
    kind = row.get("opportunity_type")
    if not kind:
        if INTERNSHIP.search(title):
            kind = "research_internship" if re.search(r"\bresearch\b", title, re.I) else "internship"
        elif PROGRAM.search(title):
            kind = "graduate_development_program" if re.search(r"\bgraduate\b", title, re.I) else "early_talent_program"
        else:
            return None, "outside_opportunity_scope"
    if kind not in {"internship", "research_internship", "graduate_development_program", "early_talent_program"}:
        return None, "invalid_opportunity_type"

    published = row.get("published_date")
    if published:
        observed = date.fromisoformat(published)
        if not start <= observed <= as_of:
            return None, "outside_date_window"
        date_evidence = "source_publication_date"
    else:
        age = relative_days_upper(row.get("date_label", ""))
        crawl = relative_days_upper(row.get("index_crawl_label", ""))
        observed = date.fromisoformat(row["observed_date"]) if row.get("observed_date") else None
        if (platform != "linkedin" or not row.get("source_index_url") or observed is None
                or not start <= observed <= as_of or age is None or crawl is None
                or age + crawl > (observed - start).days):
            return None, "unverified_recent_date"
        date_evidence = "relative_index_listing_label"

    locations = row.get("locations") or []
    summary = (row.get("summary") or "").strip() or None
    terms = row.get("detail_terms") or []
    quality = "reviewed_summary" if summary else ("metadata_and_detail_terms" if terms else "metadata_only")
    content = "\n".join(filter(None, [title, company, ", ".join(locations), summary, ", ".join(terms)]))
    return {
        "doc_id": f"CL-{platform.upper()}-{source_id}", "title": title, "company": company,
        "locations": locations, "opportunity_type": kind, "source_platform": platform,
        "source_url": url, "source_id": source_id, "source_index_url": row.get("source_index_url"),
        "source_access": "indexed_detail" if row.get("detail_read") else (
            "indexed_listing" if row.get("source_index_url") else "reviewed_import"
        ),
        "published_date": published, "date_evidence_type": date_evidence,
        "date_label": row.get("date_label"), "index_crawl_label": row.get("index_crawl_label"),
        "date_observed_on": row.get("observed_date"),
        "application_status": row.get("application_status") or "unknown",
        "application_deadline": row.get("application_deadline"),
        "language": row.get("language"), "collected_date": as_of.isoformat(),
        "summary": summary, "detail_terms": terms, "content_type": quality, "content": content,
        "content_sha256": hashlib.sha256(content.encode()).hexdigest(),
    }, "accepted"


def build(args):
    start = months_before(args.as_of, 3)
    excluded = Counter()
    normalized = []
    for raw in read_rows(args.inputs):
        record, reason = normalize(raw, args.as_of, start)
        if record is None:
            excluded[reason] += 1
        else:
            normalized.append(record)
    # Prefer description evidence when two sources identify the same opportunity.
    quality_order = {"reviewed_summary": 0, "metadata_and_detail_terms": 1, "metadata_only": 2}
    normalized.sort(key=lambda row: (quality_order[row["content_type"]], row["doc_id"]))
    seen_sources = set()
    seen_opportunities = {}
    accepted = []
    for row in normalized:
        locations = tuple(sorted(
            LOCATION_ALIASES.get(name, name) for name in map(normalized_key, row["locations"])
        ))
        key = (normalized_key(row["company"]), normalized_key(row["title"]), locations)
        if row["doc_id"] in seen_sources:
            excluded["duplicate_source"] += 1
            continue
        seen_sources.add(row["doc_id"])
        if key in seen_opportunities:
            excluded["duplicate_company_title_location"] += 1
            seen_opportunities[key]["supporting_sources"].append({
                "source_platform": row["source_platform"], "source_url": row["source_url"],
            })
            continue
        row["supporting_sources"] = []
        seen_opportunities[key] = row
        accepted.append(row)
    accepted.sort(key=lambda row: row["doc_id"])
    if not accepted:
        raise ValueError("No records qualified for export.")
    args.output.mkdir(parents=True, exist_ok=True)
    descriptions = [row for row in accepted if row["content_type"] != "metadata_only"]
    write_jsonl(args.output / "opportunities.jsonl", accepted)
    write_jsonl(args.output / "detail_enriched.jsonl", descriptions)
    counts = Counter(row["source_platform"] for row in accepted)
    manifest = {
        "reference_date": args.as_of.isoformat(), "reference_timezone": "America/Chicago",
        "window_start_inclusive": start.isoformat(),
        "opportunities": len(accepted), "target": 1000,
        "companies": len({normalized_key(row["company"]) for row in accepted}),
        "counts_by_primary_platform": {platform: counts[platform] for platform in PLATFORMS},
        "counts_by_content_type": dict(Counter(row["content_type"] for row in accepted)),
        "counts_by_opportunity_type": dict(Counter(row["opportunity_type"] for row in accepted)),
        "counts_by_date_evidence": dict(Counter(row["date_evidence_type"] for row in accepted)),
        "counts_by_application_status": dict(Counter(row["application_status"] for row in accepted)),
        "detail_enriched_subset": len(descriptions), "excluded": dict(excluded),
        "source_listing_count": len({row["source_index_url"] for row in accepted if row["source_index_url"]}),
        "limitations": [
            "Snapshot for retrieval research; current application availability has not been verified.",
            "LinkedIn relative labels refer to indexed listings and may reflect reposts. Exact dates remain null.",
            "Detail terms are automatically matched against readable text using the CareerLens seed vocabulary.",
            "Detail terms are not full descriptions, manually labeled relevance or ground truth job requirements.",
            "The dataset is not representative of the three platforms.",
        ],
    }
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


def write_jsonl(path: Path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def api_get(url: str, params: dict, token: str) -> dict:
    request = Request(url + "?" + urlencode(params), headers={"Authorization": "Bearer " + token})
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        # Do not echo request headers, cursors, or provider response bodies.
        raise ValueError(f"{urlsplit(url).hostname} returned HTTP {exc.code}") from None
    except URLError:
        raise ValueError(f"Cannot reach {urlsplit(url).hostname}") from None


def company_accounts(path: Path, pattern: re.Pattern) -> dict[str, str]:
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, dict) or not rows:
        raise ValueError("Accounts must be a JSON object mapping public account handles to company names.")
    if any(not pattern.fullmatch(handle) or not isinstance(company, str) or not company.strip()
           for handle, company in rows.items()):
        raise ValueError("Invalid public account handle or company name.")
    return {handle.casefold(): company.strip() for handle, company in rows.items()}


def candidate(platform, post_url, company, text, timestamp, as_of):
    if not text or not timestamp or not (INTERNSHIP.search(text) or PROGRAM.search(text)) or not RECRUITING.search(text):
        return None
    published = date.fromisoformat(timestamp[:10])
    if not months_before(as_of, 3) <= published <= as_of:
        return None
    return {
        "source_platform": platform, "source_url": post_url, "company": company,
        "published_date": published.isoformat(), "post_text_for_review": text,
        "review_status": "pending",
    }


def fetch_x(args):
    token = os.environ.get("X_BEARER_TOKEN")
    if not token:
        raise ValueError("Set X_BEARER_TOKEN locally for an app with X full archive search access.")
    accounts = company_accounts(args.accounts, HANDLE)
    handles = list(accounts)
    chunks = [handles[i:i + 15] for i in range(0, len(handles), 15)]
    remaining = args.max_pages
    seen = set()
    for group in chunks:
        group_query = " OR ".join("from:" + handle for handle in group)
        query = f'({group_query}) (internship OR intern OR apprenticeship OR "graduate program" OR "graduate programme" OR "management trainee") -is:retweet -is:reply'
        start = months_before(args.as_of, 3)
        end = min(args.as_of + timedelta(days=1), datetime.now(timezone.utc).date())
        if end <= start:
            raise ValueError("No UTC dates in the requested X search window.")
        params = {
            "query": query, "start_time": f"{start}T00:00:00Z",
            "end_time": f"{end}T00:00:00Z",
            "max_results": 100, "tweet.fields": "author_id,created_at,note_tweet",
            "expansions": "author_id", "user.fields": "username",
        }
        while remaining:
            data = api_get("https://api.x.com/2/tweets/search/all", params, token)
            remaining -= 1
            users = {user["id"]: user["username"] for user in data.get("includes", {}).get("users", [])}
            for post in data.get("data", []):
                handle = users.get(post.get("author_id"), "")
                if handle.casefold() not in accounts or post["id"] in seen:
                    continue
                seen.add(post["id"])
                text = (post.get("note_tweet") or {}).get("text") or post.get("text")
                row = candidate("x", f"https://x.com/{handle}/status/{post['id']}",
                                accounts[handle.casefold()], text, post.get("created_at"), args.as_of)
                if row:
                    yield row
            next_page = data.get("meta", {}).get("next_token")
            if not next_page:
                break
            params["next_token"] = next_page
        if not remaining:
            break


def fetch_instagram(args):
    token = os.environ.get("INSTAGRAM_ACCESS_TOKEN")
    account_id = os.environ.get("INSTAGRAM_USER_ID", "")
    if not token or not account_id.isdecimal():
        raise ValueError("Set INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_USER_ID locally for Business Discovery.")
    if not re.fullmatch(r"v\d{1,2}\.\d", args.graph_version):
        raise ValueError("Invalid Meta Graph API version.")
    accounts = company_accounts(args.accounts, IG_HANDLE)
    endpoint = f"https://graph.facebook.com/{args.graph_version}/{account_id}"
    remaining = args.max_pages
    for handle, company in accounts.items():
        after = ""
        per_account = 0
        while remaining and per_account < args.pages_per_account:
            media = "media.limit(25)" + (f".after({after})" if after else "")
            fields = f"business_discovery.username({handle}){{{media}{{id,caption,permalink,timestamp}}}}"
            remaining -= 1
            per_account += 1
            try:
                data = api_get(endpoint, {"fields": fields}, token)
            except ValueError as exc:
                if "HTTP 400" not in str(exc):
                    raise
                print(f"Business Discovery did not resolve @{handle}. Check app permissions if this repeats.",
                      file=sys.stderr)
                break
            result = data.get("business_discovery", {}).get("media", {})
            page = result.get("data", [])
            for post in page:
                row = candidate("instagram", post.get("permalink"), company, post.get("caption"),
                                post.get("timestamp"), args.as_of)
                if row and row["source_url"]:
                    yield row
            paging = result.get("paging", {})
            cursor = paging.get("cursors", {}).get("after", "")
            if (not paging.get("next") or not page or cursor == after
                    or not re.fullmatch(r"[A-Za-z0-9_+/=-]+", cursor)):
                break
            after = cursor
        if not remaining:
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("build", help="Build JSONL from indexed listings or reviewed imports.")
    export.add_argument("--inputs", nargs="+", type=Path, required=True)
    export.add_argument("--output", type=Path, required=True)
    for name in ("fetch-x", "fetch-instagram"):
        fetch = commands.add_parser(name, help="Fetch candidates using an authorized platform API.")
        fetch.add_argument("--accounts", type=Path, required=True)
        fetch.add_argument("--output", type=Path, required=True)
        fetch.add_argument("--max-pages", type=int, default=10)
        if name == "fetch-instagram":
            fetch.add_argument("--pages-per-account", type=int, default=2)
            fetch.add_argument("--graph-version", default="v27.0")
    for command in commands.choices.values():
        command.add_argument("--as-of", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    try:
        if args.command == "build":
            build(args)
        else:
            if args.max_pages < 1 or getattr(args, "pages_per_account", 1) < 1:
                raise ValueError("Page limits must be positive.")
            rows = iter((fetch_x if args.command == "fetch-x" else fetch_instagram)(args))
            first = next(rows, None)
            from itertools import chain

            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_jsonl(args.output, chain([first], rows) if first is not None else ())
            print(f"Saved candidates for review to {args.output}.")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()

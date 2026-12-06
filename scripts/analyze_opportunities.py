"""Analyze CareerLens opportunities with Azure OpenAI and export a resumable JSONL index."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from openai import APIConnectionError, APIStatusError, AzureOpenAI, OpenAI

from careerlens.config import AzureSettings, load_env
from careerlens.opportunity_analysis import (
    COUNTRY_REGIONS, TOPIC_SEEDS, extract_opportunity, make_index_row, prepare_record, topic_prompt,
)

CORPUS = ROOT / "data" / "social_opportunities_2026-12-05"


def rows_by_id(path: Path) -> dict[str, dict]:
    rows = {}
    with path.open(encoding="utf-8-sig") as source:
        for number, line in enumerate(source, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            doc_id = row.get("doc_id") if isinstance(row, dict) else None
            if not isinstance(doc_id, str) or not doc_id.strip() or doc_id in rows:
                raise ValueError(f"{path.name}, line {number}: missing or duplicate doc_id.")
            rows[doc_id] = row
    return rows


def write_index(path: Path, index: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                dir=path.parent, delete=False, suffix=".tmp") as temp:
            temp_path = Path(temp.name)
            for row in index.values():
                temp.write(json.dumps(row, ensure_ascii=False) + "\n")
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def fingerprint(*values) -> str:
    data = json.dumps(values, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def configured_client(settings: AzureSettings):
    if not settings.configured:
        raise ValueError("Fill AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY and AZURE_OPENAI_DEPLOYMENT in the project .env.")
    if "your-resource" in settings.endpoint.lower():
        raise ValueError("Replace the Azure Endpoint placeholder in the project .env.")
    settings.validate()
    options = {"api_key": settings.api_key, "timeout": 60.0, "max_retries": 1}
    if settings.api_version:
        return AzureOpenAI(azure_endpoint=settings.endpoint, api_version=settings.api_version, **options)
    return OpenAI(base_url=settings.v1_base_url, **options)


def safe_api_error(error: APIStatusError) -> str:
    status = error.status_code
    hints = {
        400: "Check that the model deployment supports the requested API and structured output.",
        401: "Check that the key belongs to the Azure resource in the Endpoint.",
        403: "Check deployment permissions and whether API key access is enabled.",
        404: "Check the Azure resource endpoint and exact model deployment name.",
        429: "Rate limit or quota reached. Wait or lower --workers, then resume the same command.",
    }
    return f"Azure HTTP {status}. " + hints.get(status, "Retry the same command later.")


def run(args):
    if args.output.resolve() == args.input.resolve():
        raise ValueError("Use an output path different from the input corpus.")
    rows = rows_by_id(args.input)
    if args.doc_id:
        missing = set(args.doc_id) - rows.keys()
        if missing:
            raise ValueError(f"Unknown doc_id(s): {', '.join(sorted(missing))}")
        rows = {doc_id: rows[doc_id] for doc_id in dict.fromkeys(args.doc_id)}
    existing = rows_by_id(args.output) if args.output.exists() else {}
    countries = json.loads(COUNTRY_REGIONS.read_text(encoding="utf-8"))["countries"]
    seeds = json.loads(TOPIC_SEEDS.read_text(encoding="utf-8"))
    prompt, topic_ids = topic_prompt(seeds)
    settings = AzureSettings.from_env()
    configuration = fingerprint(settings.endpoint, settings.deployment, settings.api_version,
                                settings.output_format, countries, prompt)
    pending = []
    skipped = 0
    for doc_id, row in rows.items():
        if not isinstance(row.get("title"), str) or not isinstance(row.get("company"), str):
            raise ValueError(f"{doc_id}: title and company must be present.")
        record = prepare_record(row, countries)
        digest = fingerprint(configuration, record)
        if existing.get(doc_id, {}).get("analysis", {}).get("input_sha256") == digest:
            skipped += 1
        else:
            pending.append((doc_id, record, digest))
    # Explicitly requested IDs keep the caller's order. Default pilots prefer richer records.
    if not args.doc_id:
        priorities = {"description": 0, "indexed_terms": 1, "listing_only": 2}
        pending.sort(key=lambda item: priorities[item[1]["evidence_level"]])
    chosen = pending if args.all else pending[:args.limit]
    print(f"Selected {len(chosen)} of {len(pending)} pending records. Reused: {skipped}.", flush=True)
    counts = dict(Counter(record["evidence_level"] for _, record, _ in chosen))
    print("Selected source evidence:", counts, flush=True)
    if args.dry_run:
        print(f"Dry run only. No API calls or output writes. Destination: {args.output}", flush=True)
        return
    if not chosen:
        return

    failures = []
    usage_total = Counter()
    completed = 0
    with configured_client(settings) as client, ThreadPoolExecutor(max_workers=args.workers) as pool:
        def analyze(item):
            doc_id, record, digest = item
            extraction, usage = extract_opportunity(client, settings, prompt, record)
            result = make_index_row(doc_id, record, extraction, countries, topic_ids)
            result["analysis"].update(deployment=settings.deployment, input_sha256=digest, usage=usage)
            return result, usage

        # Run one request alone first so credential errors do not launch a batch.
        start = 0
        while start < len(chosen):
            size = args.workers if start else 1
            group = chosen[start:start + size]
            tasks = [pool.submit(analyze, item) for item in group]
            stop = None
            for (doc_id, _, _), future in zip(group, tasks):
                try:
                    result, usage = future.result()
                except APIStatusError as exc:
                    stop = safe_api_error(exc)
                except APIConnectionError:
                    stop = "Cannot connect to Azure or the request timed out. Check access and then resume."
                except ValueError:
                    failures.append(doc_id)
                    print(f"{doc_id}: incomplete or invalid model output; not saved.", file=sys.stderr, flush=True)
                else:
                    existing[doc_id] = result
                    usage_total.update(usage)
                    completed += 1
            if completed:
                write_index(args.output, existing)
            if stop:
                raise ValueError(f"{stop} Saved {completed} new results before stopping.")
            start += len(group)
            if start == 1 or start == len(chosen) or start // 20 != (start - len(group)) // 20:
                print(f"Processed {start}/{len(chosen)}. Saved this run: {completed}.", flush=True)
    print(f"Output: {args.output}\nNew results: {completed}. Total in file: {len(existing)}. "
          f"Failed this run: {len(failures)}.\nReported Azure token usage: {dict(usage_total)}")
    if failures:
        raise ValueError("Some records returned invalid output. Rerun the same command to retry unfinished records.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=CORPUS / "opportunities.jsonl")
    parser.add_argument("--output", type=Path, default=CORPUS / "opportunity_topics.jsonl")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--limit", type=int, default=10, help="Maximum new or changed records (default: 10).")
    scope.add_argument("--all", action="store_true", help="Analyze every new or changed record in scope.")
    parser.add_argument("--doc-id", action="append", help="Analyze only this ID. May be repeated.")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--dry-run", action="store_true", help="Preview selection without Azure calls or writes.")
    args = parser.parse_args()
    if args.limit < 1 or not 1 <= args.workers <= 8:
        parser.error("--limit must be positive and --workers must be between 1 and 8.")
    try:
        load_env(ROOT / ".env")
        run(args)
    except (ValueError, OSError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()

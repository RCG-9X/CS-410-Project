"""Rebuild the topic catalog entirely from the local, editable seed files."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from careerlens.topics import TOPIC_DIR, build_catalog, summarize_catalog


def main():
    catalog = build_catalog()
    summary_path = ROOT / "outputs" / "topics" / "topic_summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    for path, data in (
        (TOPIC_DIR / "topic_catalog.json", catalog),
        (summary_path, summarize_catalog(catalog)),
    ):
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Built {catalog['topic_count']} topics in {catalog['domain_count']} domains, "
          f"sharing {catalog['vocabulary_size']} words. "
          f"Reference: {catalog['reference_topic_count']}; extensions: {catalog['extension_topic_count']}.")
    print("Manual priors only; no LLM calls or corpus training.")


if __name__ == "__main__":
    main()

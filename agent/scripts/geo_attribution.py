"""Attribute geographic evidence tags to what the retrieved snippet says.

For any research execution this separates two signals from stored data alone:
an evidence item whose snippet does NOT mention the geography but whose
geo_relevance IS target_market was tagged by something other than the snippet
text. Comparing the tag rate between snippet-mentioning and non-mentioning
evidence shows whether geographic tagging reflects the retrieved text.

Usage: python scripts/geo_attribution.py [execution_id] [geography]
"""
import json
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv
import psycopg

AGENT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(AGENT_DIR / ".env")

# Defaults reproduce the run recorded in the feature documents.
EXEC = (
    sys.argv[1] if len(sys.argv) > 1
    else "aaec1c5f-d8bf-4e43-8d45-1068a82155b3"
)
GEO = sys.argv[2] if len(sys.argv) > 2 else "argentina"
pattern = re.compile(r"\b" + GEO + r"\b")

with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT result_body FROM agent.research_executions WHERE execution_id = %s::uuid",
            (EXEC,),
        )
        body = cur.fetchone()[0]

body = body if isinstance(body, dict) else json.loads(body)
ev = body.get("evidence") or []

snippet_hits = 0
geo_tagged = 0
reader_added = 0
reader_enriched = 0
conf_enriched = {"low": 0, "medium": 0, "high": 0}
conf_plain = {"low": 0, "medium": 0, "high": 0}
geo_enriched = 0
geo_plain = 0
text_len_enriched = []

for e in ev:
    snippet = f"{e.get('title') or ''} {e.get('observation') or ''}"
    has_snippet_geo = pattern.search(snippet.lower()) is not None
    tagged = e.get("geo_relevance") == "target_market"
    md = e.get("source_metadata") if isinstance(e.get("source_metadata"), dict) else {}
    reader = md.get("reader")
    enriched = isinstance(reader, dict)

    if has_snippet_geo:
        snippet_hits += 1
    if tagged:
        geo_tagged += 1
    if enriched:
        reader_enriched += 1
        conf_enriched[e.get("confidence", "low")] += 1
        if tagged:
            geo_enriched += 1
        text_len_enriched.append(len(reader.get("text") or ""))
    else:
        conf_plain[e.get("confidence", "low")] += 1
        if tagged:
            geo_plain += 1
    if tagged and not has_snippet_geo:
        reader_added += 1

print(f"evidence total: {len(ev)}")
print(f"snippet mentions '{GEO}': {snippet_hits}")
print(f"geo_relevance == target_market: {geo_tagged}")
print(f"  of which added by the reader merge (snippet lacks it): {reader_added}")
print(f"reader_enriched: {reader_enriched}")
print()
print(f"geo rate among reader-enriched: {geo_enriched}/{reader_enriched}")
print(f"geo rate among not enriched:    {geo_plain}/{len(ev) - reader_enriched}")
print()
print(f"confidence enriched: {conf_enriched}")
print(f"confidence plain:    {conf_plain}")
if text_len_enriched:
    print(f"reader text chars: mean {sum(text_len_enriched)/len(text_len_enriched):.0f} "
          f"min {min(text_len_enriched)} max {max(text_len_enriched)}")
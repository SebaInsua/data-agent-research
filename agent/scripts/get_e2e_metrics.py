import json
import os
import sys
from pathlib import Path
from dotenv import load_dotenv
import psycopg

AGENT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(AGENT_DIR / ".env")

database_url = os.environ.get("DATABASE_URL")

# Usage: python scripts/get_e2e_metrics.py [execution_id]
# Default reproduces the baseline run recorded in the feature documents.
EXEC_ID = (
    sys.argv[1] if len(sys.argv) > 1
    else "b2ce2add-7753-45e9-90c1-3ed44c6ce0b5"
)

with psycopg.connect(database_url) as conn:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT result_body FROM agent.research_executions WHERE execution_id = %s::uuid",
            (EXEC_ID,),
        )
        row = cur.fetchone()

result_body = row[0]
if isinstance(result_body, str):
    result_body = json.loads(result_body)

print("evidence_count (key):", result_body.get("evidence_count"))
print("len(evidence):", len(result_body.get("evidence", [])))
print("discarded_count:", result_body.get("discarded_count"))
print("candidates:", len(result_body.get("candidates", [])))
print("status:", result_body.get("status"))
print("report_status:", result_body.get("report_status"))

print("\n--- NICHE RANKING ---")
nr = result_body.get("niche_ranking")
print(json.dumps(nr, ensure_ascii=False, indent=2)[:2500])

print("\n--- EXECUTIVE SUMMARY ---")
es = result_body.get("executive_summary")
if isinstance(es, str):
    print(es[:800])
else:
    print(json.dumps(es, ensure_ascii=False)[:800])

print("\n--- LIMITATIONS ---")
lim = result_body.get("limitations")
print(json.dumps(lim, ensure_ascii=False)[:800])

# Domain diversity of evidence
ev = result_body.get("evidence", [])
from urllib.parse import urlparse
domains = set()
for e in ev:
    u = e.get("url") or e.get("source") or ""
    try:
        domains.add(urlparse(u).netloc)
    except Exception:
        pass
print("\n--- EVIDENCE DOMAINS ---")
print("unique domains:", len(domains))

# Confidence distribution
conf = {}
for e in ev:
    c = e.get("confidence", "?")
    conf[c] = conf.get(c, 0) + 1
print("confidence dist:", conf)
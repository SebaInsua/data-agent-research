import json
import os
import time
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
import psycopg

AGENT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(AGENT_DIR / ".env")
database_url = os.environ.get("DATABASE_URL")

TERMINAL = {"succeeded", "failed", "cancelled", "expired", "tombstoned"}


def metrics(result_body):
    if isinstance(result_body, str):
        result_body = json.loads(result_body)
    ev = result_body.get("evidence") or []
    domains = set()
    for e in ev:
        try:
            domains.add(urlparse(e.get("url") or e.get("source") or "").netloc)
        except Exception:
            pass
    conf = {}
    for e in ev:
        conf[e.get("confidence", "?")] = conf.get(e.get("confidence", "?"), 0) + 1
    geo = sum(1 for e in ev if e.get("geo_relevance") == "target_market")
    reader = sum(
        1 for e in ev
        if isinstance(e.get("source_metadata"), dict) and "reader" in e["source_metadata"]
    )
    degraded = sum(1 for e in ev if e.get("data_mode") == "degraded")
    commercial = sum(
        1 for e in ev
        if isinstance(e.get("source_metadata"), dict)
        and any(e["source_metadata"].get(f) is not None
                for f in ("price", "sales_count", "reviews_count"))
    )
    return {
        "evidence": len(ev),
        "domains": len(domains),
        "candidates": len(result_body.get("candidates") or []),
        "geo_matches": geo,
        "reader_enriched": reader,
        "degraded": degraded,
        "commercial": commercial,
        "confidence": conf,
    }


with psycopg.connect(database_url) as conn:
    with conn.cursor() as cur:
        # Wait for the newest execution to finish.
        for _ in range(40):
            cur.execute(
                """
                SELECT execution_id, state, ended_at, created_at, request_body, result_body
                FROM agent.research_executions
                ORDER BY created_at DESC LIMIT 1
                """
            )
            row = cur.fetchone()
            if row and row[1] in TERMINAL:
                break
            time.sleep(15)
        else:
            print("TIMEOUT: la ejecucion no termino en el limite de espera")

        cur.execute(
            """
            SELECT execution_id, state, created_at, request_body, result_body
            FROM agent.research_executions
            ORDER BY created_at DESC LIMIT 4
            """
        )
        rows = cur.fetchall()

for execution_id, state, created_at, request_body, result_body in rows:
    req = request_body if isinstance(request_body, dict) else json.loads(request_body or "{}")
    print("=" * 70)
    print(f"execution: {execution_id}")
    print(f"state: {state}  created: {created_at}")
    print(f"geography: {req.get('geography')!r}  market: {req.get('market')!r}  "
          f"segment: {req.get('target_segment')!r}")
    if result_body is None:
        print("result_body: None")
        continue
    m = metrics(result_body)
    print(f"evidence={m['evidence']} domains={m['domains']} candidates={m['candidates']}")
    print(f"geo_matches={m['geo_matches']}/{m['evidence']}  reader_enriched={m['reader_enriched']}")
    print(f"degraded={m['degraded']}  commercial={m['commercial']}")
    print(f"confidence: {m['confidence']}")
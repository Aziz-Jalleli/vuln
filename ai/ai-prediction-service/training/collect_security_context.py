#!/usr/bin/env python3
"""Collect latest-version security context from OSV and deps.dev.

This is analysis/inference data, not training labels for the maintenance
classifier: current findings cannot safely label historical outcomes.
Usage: python training/collect_security_context.py [--limit 100]
"""
import argparse
import gzip
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "data" / "npm_release_history.jsonl.gz"
OUT = ROOT / "data" / "security_context.jsonl.gz"


def package_rows(limit=None):
    rows = {}
    with gzip.open(HISTORY, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row.get("error"):
                continue
            versions = [v for v, published in row.get("releases", []) if isinstance(published, str)]
            if versions:
                rows[row["name"]] = {"name": row["name"], "version": row.get("latest") or versions[-1]}
    names = sorted(rows)
    return [rows[n] for n in names[:limit]] if limit else [rows[n] for n in names]


def fetch(client, item):
    name, version = item["name"], item["version"]
    record = {"name": name, "version": version}
    try:
        r = client.post("https://api.osv.dev/v1/query", json={
            "package": {"name": name, "ecosystem": "npm"}, "version": version
        })
        r.raise_for_status()
        record["osv"] = r.json().get("vulns", [])
    except Exception as exc:
        record["osv_error"] = str(exc)[:300]
    try:
        url = ("https://api.deps.dev/v3/systems/npm/packages/" + quote(name, safe="") +
               "/versions/" + quote(version, safe=""))
        r = client.get(url)
        if r.status_code == 404:
            record["depsdev"] = None
        else:
            r.raise_for_status()
            record["depsdev"] = r.json()
    except Exception as exc:
        record["depsdev_error"] = str(exc)[:300]
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, help="Limit packages for a small collection run")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    items = package_rows(args.limit)
    OUT.parent.mkdir(exist_ok=True)
    tmp = OUT.with_suffix(OUT.suffix + ".tmp")
    failed = 0
    with httpx.Client(headers={"User-Agent": "Vulnexus-ai-prediction-service/0.1"},
                      timeout=30, follow_redirects=True) as client, \
            gzip.open(tmp, "wt", encoding="utf-8") as stream, \
            ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(fetch, client, item) for item in items]
        for idx, future in enumerate(as_completed(futures), 1):
            record = future.result()
            failed += bool(record.get("osv_error") and record.get("depsdev_error"))
            stream.write(json.dumps(record, separators=(",", ":")) + "\n")
            if idx % 100 == 0:
                print(f"{idx}/{len(items)}", flush=True)
    tmp.replace(OUT)
    print(json.dumps({"records": len(items), "both_sources_failed": failed, "output": str(OUT)}))


if __name__ == "__main__":
    main()

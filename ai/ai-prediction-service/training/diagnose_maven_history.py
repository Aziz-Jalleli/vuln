#!/usr/bin/env python3
"""Check whether data/maven_release_history.jsonl.gz is complete, by comparing a random sample of artifacts with
Maven Central's own maven-metadata.xml (authoritative version list). Read-only; ~1 request/second; stops on 403/429.

Usage: python training/diagnose_maven_history.py [--sample 60] [--seed 1]
"""
import argparse
import gzip
import json
import random
import time
import xml.etree.ElementTree as ET
from pathlib import Path

CENTRAL = "https://repo.maven.apache.org/maven2"
ROOT = Path(__file__).resolve().parent.parent


def parse_metadata(xml_bytes: bytes) -> dict:
    root = ET.fromstring(xml_bytes)
    versions = [v.text.strip() for v in root.iter("version") if v.text and v.text.strip()]
    last = next((n.text.strip() for n in root.iter("lastUpdated") if n.text), None)
    return {"versions": versions, "last_updated": last}          # lastUpdated = yyyyMMddHHmmss (UTC)


def compare(file_versions: list[str], file_newest: str, meta: dict) -> dict:
    missing = [v for v in meta["versions"] if v not in set(file_versions)]
    return {"central_versions": len(meta["versions"]), "file_versions": len(file_versions), "missing_in_file": len(missing),
            "missing_sample": missing[-5:], "central_last_updated": meta["last_updated"], "file_newest_release": file_newest}


def main():
    import httpx
    ap = argparse.ArgumentParser()
    ap.add_argument("--history", type=Path, default=ROOT / "data" / "maven_release_history.jsonl.gz")
    ap.add_argument("--sample", type=int, default=60)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    rows = []
    with gzip.open(a.history, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("releases"):
                rows.append(r)
    sample = random.Random(a.seed).sample(rows, min(a.sample, len(rows)))
    results = []
    with httpx.Client(headers={"User-Agent": "Vulnexus-maintenance-model/0.1"}, follow_redirects=True, timeout=30) as client:
        for r in sample:
            group, artifact = r["name"].split(":", 1)
            time.sleep(1.0)
            resp = client.get(f"{CENTRAL}/{group.replace('.', '/')}/{artifact}/maven-metadata.xml")
            if resp.status_code in (403, 429):
                raise SystemExit(f"HTTP {resp.status_code} from Maven Central: stopping.")
            if resp.status_code != 200:
                continue
            res = compare([v for v, _ in r["releases"]], max(d for _, d in r["releases"]), parse_metadata(resp.content))
            results.append({"name": r["name"], **res})
    n = len(results)
    stale = [x for x in results if x["central_last_updated"] and x["central_last_updated"][:8] > x["file_newest_release"][:10].replace("-", "")]
    summary = {"artifacts_compared": n,
               "artifacts_with_versions_missing_in_file": sum(x["missing_in_file"] > 0 for x in results),
               "total_central_versions": sum(x["central_versions"] for x in results),
               "total_missing_in_file": sum(x["missing_in_file"] for x in results),
               "artifacts_updated_on_central_after_newest_release_in_file": len(stale)}
    print(json.dumps(summary, indent=2))
    worst = sorted(results, key=lambda x: -x["missing_in_file"])[:10]
    for x in worst:
        print(f"{x['name']}: central {x['central_versions']} vs file {x['file_versions']} "
              f"(missing {x['missing_in_file']}, e.g. {x['missing_sample']}); central last updated {x['central_last_updated']}, "
              f"file newest {x['file_newest_release'][:10]}")


if __name__ == "__main__":
    main()

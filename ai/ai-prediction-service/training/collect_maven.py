#!/usr/bin/env python3
"""Collect version history for an explicit list of Maven coordinates.

Do not enumerate Maven Central. Provide one exact groupId:artifactId per line
in data/maven_coordinates.txt. A 403/429 response stops the run immediately.
"""
import argparse
import gzip
import json
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = DATA / "maven_release_history.jsonl.gz"
SEARCH = "https://search.maven.org/solrsearch/select"
CENTRAL = "https://repo.maven.apache.org/maven2"
ROWS = 200
REQUEST_INTERVAL_SECONDS = 1.0


def request_with_timeout_retries(client, url, **kwargs):
    for attempt in range(3):
        time.sleep(REQUEST_INTERVAL_SECONDS)
        try:
            return client.get(url, **kwargs)
        except httpx.TimeoutException:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def get_json(client, params):
    for attempt in range(4):
        response = request_with_timeout_retries(client, SEARCH, params=params, timeout=45)
        if response.status_code in (403, 429):
            raise RuntimeError(f"Maven Central returned HTTP {response.status_code}; stopping collection. Do not retry automatically.")
        if response.status_code in (502, 503, 504):
            if attempt == 3:
                response.raise_for_status()
            time.sleep(2 ** attempt)
            continue
        response.raise_for_status()
        return response.json()
    return {}


def list_artifact_versions(client, coordinate):
    group, artifact = coordinate.split(":", 1)
    found, start, docs = None, 0, []
    while found is None or start < found:
        payload = get_json(client, {"q": f"g:{group} AND a:{artifact}", "core": "gav", "rows": ROWS,
                                    "start": start, "wt": "json"})
        response = payload.get("response") or {}
        found = int(response.get("numFound") or 0)
        page = response.get("docs") or []
        if not page:
            break
        docs.extend(page)
        start += len(page)
    return docs


def github_repo(value):
    raw = str(value or "").strip()
    raw = re.sub(r"^(scm:)?git(?::|\+|@)", "", raw, flags=re.IGNORECASE)
    raw = raw.removeprefix("ssh://git@").removeprefix("git+")
    raw = raw.replace("git@github.com:", "https://github.com/")
    parsed = urlparse(raw if "://" in raw else "https://" + raw)
    if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
        return None
    parts = [part for part in parsed.path.split("/") if part]
    return f"{parts[0]}/{parts[1].removesuffix('.git')}" if len(parts) >= 2 else None


def scm_repo(client, group, artifact, version):
    path = "/".join(group.split("."))
    url = f"{CENTRAL}/{path}/{artifact}/{version}/{artifact}-{version}.pom"
    response = request_with_timeout_retries(client, url, timeout=30)
    if response.status_code in (403, 429):
        raise RuntimeError(f"Maven Central returned HTTP {response.status_code} while fetching a POM; stopping collection.")
    if response.status_code != 200:
        return None
    try:
        root = ET.fromstring(response.content)
    except ET.ParseError:
        return None
    scm = next((node for node in root.iter() if node.tag.endswith("}scm") or node.tag == "scm"), None)
    if scm is None:
        return None
    for child in scm:
        if child.tag.endswith("}url") or child.tag == "url":
            repo = github_repo(child.text)
            if repo:
                return repo
    for child in scm:
        if child.tag.endswith("}connection") or child.tag == "connection":
            repo = github_repo(child.text)
            if repo:
                return repo
    return None


def collect_artifact(coordinate):
    group, artifact = coordinate.split(":", 1)
    print(f"Fetching version history: {coordinate}", flush=True)
    with httpx.Client(headers={"User-Agent": "Vulnexus-maintenance-model/0.1"}, follow_redirects=True) as client:
        version_rows = list_artifact_versions(client, coordinate)
        releases = sorted({(str(row["v"]), int(row["timestamp"])) for row in version_rows
                           if row.get("v") and row.get("timestamp") is not None}, key=lambda item: item[1])
        if not releases:
            print(f"No version history found: {coordinate}", flush=True)
            return None
        print(f"Fetching artifact POM: {coordinate} ({len(releases)} versions)", flush=True)
        repo = scm_repo(client, group, artifact, releases[-1][0])
    return {"name": coordinate, "ecosystem": "Maven", "repository": repo,
            "releases": [[version, datetime.fromtimestamp(stamp / 1000, timezone.utc).isoformat()
                          .replace("+00:00", "Z")] for version, stamp in releases]}


def save_records(records):
    temp = OUT.with_suffix(OUT.suffix + ".tmp")
    with gzip.open(temp, "wt", encoding="utf-8") as stream:
        for name in sorted(records):
            stream.write(json.dumps(records[name], separators=(",", ":")) + "\n")
    temp.replace(OUT)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--coordinates-file", type=Path, default=DATA / "maven_coordinates.txt",
                        help="Explicit groupId:artifactId list; no Maven Central catalog scan is performed")
    parser.add_argument("--limit", type=int, default=0, help="Optional cap on the explicit coordinate list")
    parser.add_argument("--workers", type=int, default=3, help="Concurrent requests (Maven Central 403/429 stops the run safely)")
    args = parser.parse_args()
    if not args.coordinates_file.exists():
        raise SystemExit(f"Create {args.coordinates_file} with one exact groupId:artifactId per line.")
    coordinates = []
    for line in args.coordinates_file.read_text(encoding="utf-8-sig").splitlines():
        coordinate = line.partition("#")[0].strip()
        if coordinate:
            if coordinate.count(":") != 1 or any(char.isspace() for char in coordinate):
                raise SystemExit(f"Invalid Maven coordinate: {coordinate}")
            coordinates.append(coordinate)
    coordinates = list(dict.fromkeys(coordinates))
    if args.limit > 0:
        coordinates = coordinates[:args.limit]

    records = {}
    if OUT.exists():
        with gzip.open(OUT, "rt", encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row.get("releases"):
                    records[row["name"]] = row
    todo = [coordinate for coordinate in coordinates if coordinate not in records]
    print(json.dumps({"explicit_coordinates": len(coordinates), "already_collected": len(records),
                      "to_collect": len(todo)}, ensure_ascii=False), flush=True)

    # Create a valid empty checkpoint before network work starts.
    save_records(records)
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(collect_artifact, coordinate): coordinate for coordinate in todo}
        for index, future in enumerate(as_completed(futures), 1):
            coordinate = futures[future]
            try:
                row = future.result()
            except RuntimeError as exc:
                message = str(exc)
                if "HTTP 403" in message or "HTTP 429" in message:
                    for pending in futures:
                        pending.cancel()
                    save_records(records)
                    raise SystemExit(f"Stopped at {coordinate}: {message}")
                print(f"Skipped for this pass: {coordinate}: {type(exc).__name__}: {message}", flush=True)
                row = None
            except Exception as exc:
                print(f"Skipped for this pass: {coordinate}: {type(exc).__name__}: {exc}", flush=True)
                row = None
            if row:
                records[coordinate] = row
            if index % 5 == 0 or index == len(todo):
                save_records(records)
                print(f"{index}/{len(todo)} explicit artifacts; saved {len(records)} records", flush=True)
    save_records(records)
    print(json.dumps({"saved_artifacts": len(records),
                      "with_github_repository": sum(bool(row.get("repository")) for row in records.values()),
                      "output": str(OUT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

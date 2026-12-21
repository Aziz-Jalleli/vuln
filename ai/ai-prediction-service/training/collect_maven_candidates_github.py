#!/usr/bin/env python3
"""Build a curated Maven coordinate list from popular public GitHub POMs.

This searches a bounded set of public Java/Maven repositories, reads only each
repository's root pom.xml, and extracts declared Maven coordinates. It does
not enumerate Maven Central. The result is a candidate list, not training data.

Requires GITHUB_TOKEN. Usage: python training/collect_maven_candidates_github.py
"""
import argparse
import json
import os
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
COORDINATES = DATA / "maven_coordinates.txt"
SOURCES = DATA / "maven_github_candidate_sources.json"
SEARCH = "https://api.github.com/search/repositories"
RAW = "https://raw.githubusercontent.com"
# Each GitHub repository search returns at most 1,000 matches. Split by query
# and popularity bands, then deduplicate, so a single broad query does not cap
# the candidate pool at its first 1,000 results.
QUERIES = [
    "topic:maven language:Java stars:1..19",
    "topic:maven language:Java stars:20..99",
    "topic:maven language:Java stars:100..999",
    "topic:maven language:Java stars:>=1000",
    "maven language:Java stars:1..99",
    "maven language:Java stars:100..999",
    "maven language:Java stars:>=1000",
    "apache maven language:Java stars:>=1",
    "maven language:Java created:2008-01-01..2013-12-31",
    "maven language:Java created:2014-01-01..2017-12-31",
    "maven language:Java created:2018-01-01..2021-12-31",
    "maven language:Java created:2022-01-01..2026-12-31",
]


def search_repositories(client, query, max_pages):
    found = []
    for page in range(1, max_pages + 1):
        response = client.get(SEARCH, params={"q": query, "sort": "stars", "order": "desc",
                                              "per_page": 100, "page": page}, timeout=45)
        if response.status_code in (403, 429):
            raise RuntimeError("GitHub search rate limit/403; stop and follow the response reset headers before retrying.")
        response.raise_for_status()
        payload = response.json()
        items = payload.get("items") or []
        found.extend(item for item in items if not item.get("fork") and not item.get("archived"))
        if len(items) < 100 or page * 100 >= min(int(payload.get("total_count") or 0), 1000):
            break
        # Authenticated GitHub search is limited; space requests instead of fanning out.
        time.sleep(2.5)
    return found


def parse_coordinates(content):
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return set()
    coordinates = set()
    for dependency in (node for node in root.iter() if node.tag.endswith("}dependency") or node.tag == "dependency"):
        group = next((node.text for node in dependency if node.tag.endswith("}groupId") or node.tag == "groupId"), None)
        artifact = next((node.text for node in dependency if node.tag.endswith("}artifactId") or node.tag == "artifactId"), None)
        if not group or not artifact:
            continue
        group, artifact = group.strip(), artifact.strip()
        if "${" in group or "${" in artifact or not group or not artifact:
            continue
        coordinates.add(f"{group}:{artifact}")
    return coordinates


def read_pom(client, repository):
    full_name = repository["full_name"]
    branch = quote(repository.get("default_branch") or "main", safe="/")
    url = f"{RAW}/{full_name}/{branch}/pom.xml"
    try:
        response = client.get(url, timeout=30)
        if response.status_code != 200:
            return full_name, set()
        return full_name, parse_coordinates(response.content)
    except httpx.HTTPError:
        return full_name, set()


def write_outputs(sources):
    DATA.mkdir(parents=True, exist_ok=True)
    lines = ["# Candidates extracted from public GitHub POMs; not an exhaustive Maven catalog.",
             "# Ordered by number of distinct GitHub consumer repositories.",
             "# Rebuild with training/collect_maven_candidates_github.py"]
    lines.extend(sorted(sources, key=lambda name: (-len(sources[name]), name)))
    temp = COORDINATES.with_suffix(".txt.tmp")
    temp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temp.replace(COORDINATES)
    SOURCES.write_text(json.dumps({coordinate: sorted(repositories)
                                   for coordinate, repositories in sorted(sources.items())},
                                  indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-repositories", type=int, default=10000)
    parser.add_argument("--max-coordinates", type=int, default=10000)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("Set GITHUB_TOKEN locally before collecting GitHub repository metadata.")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "Vulnexus-maintenance-model"}

    repositories = {}
    with httpx.Client(headers=headers) as client:
        for query in QUERIES:
            for item in search_repositories(client, query, max_pages=10):
                repositories.setdefault(item["full_name"].lower(), item)
        selected = list(repositories.values())[:args.max_repositories]
        print(json.dumps({"github_repositories_selected": len(selected)}, ensure_ascii=False), flush=True)

        sources = {}
        pom_files_with_dependencies = 0
        with ThreadPoolExecutor(max_workers=max(1, min(args.workers, 4))) as pool:
            futures = [pool.submit(read_pom, client, repository) for repository in selected]
            for index, future in enumerate(as_completed(futures), 1):
                repository, coordinates = future.result()
                pom_files_with_dependencies += bool(coordinates)
                for coordinate in coordinates:
                    sources.setdefault(coordinate, set()).add(repository)
                if index % 100 == 0 or index == len(futures):
                    ranked = sorted(sources, key=lambda name: (-len(sources[name]), name))
                    keep = set(ranked[:args.max_coordinates])
                    write_outputs({name: sources[name] for name in keep})
                    print(json.dumps({"repositories_read": index, "pom_files_with_dependencies":
                                      pom_files_with_dependencies,
                                      "unique_coordinates": len(sources), "saved_candidates": len(keep)},
                                     ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()

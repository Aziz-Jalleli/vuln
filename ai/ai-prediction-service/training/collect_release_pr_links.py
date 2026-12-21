#!/usr/bin/env python3
"""Measure how often npm releases followed a merged GitHub PR.

For each npm release in the historical feature windows, searches for at least
one PR merged in the 30 days before that release. The feature is the share of
releases with such a preceding merge. This is historical feature data only;
it does not change labels.

Requires GITHUB_TOKEN. Search requests are batched by release and the output is
resumable. Usage: python training/collect_release_pr_links.py [--limit 100]
"""
import argparse
import gzip
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from github_auth import load_github_token
except ModuleNotFoundError:
    from training.github_auth import load_github_token

import httpx

ROOT = Path(__file__).resolve().parent.parent
INFO = ROOT / "data" / "dataset_info.json"
HISTORY = ROOT / "data" / "npm_release_history.jsonl.gz"
GITHUB_ACTIVITY = ROOT / "data" / "github_activity.jsonl.gz"
OUT = ROOT / "data" / "github_release_pr_links.jsonl.gz"
CHECKPOINT = ROOT / "data" / "github_release_pr_links.checkpoint.jsonl"
GRAPHQL = "https://api.github.com/graphql"
BATCH_SEARCHES = 20


def parse_iso(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def search_datetime(value):
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def load_input():
    info = json.loads(INFO.read_text(encoding="utf-8"))
    t_train = datetime.fromisoformat(info["t_train"]).replace(tzinfo=timezone.utc)
    t_test = datetime.fromisoformat(info["t_test"]).replace(tzinfo=timezone.utc)
    t_early = t_train - timedelta(days=365)
    windows = {
        "early": (t_early - timedelta(days=365), t_early),
        "train": (t_train - timedelta(days=365), t_train),
        "test": (t_test - timedelta(days=365), t_test),
    }

    packages = {}
    with gzip.open(HISTORY, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row.get("error"):
                continue
            releases = []
            for version, published in row.get("releases", []):
                if isinstance(published, str):
                    try:
                        releases.append((version, parse_iso(published)))
                    except (TypeError, ValueError):
                        continue
            packages[row["name"]] = releases

    repos = {}
    with gzip.open(GITHUB_ACTIVITY, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row.get("repository") and not row.get("error"):
                repos[row["package"]] = row["repository"]
    return info, windows, packages, repos


def graph_query(searches):
    declarations = ", ".join(f"$q{i}:String!" for i in range(len(searches)))
    fields = "\n".join(
        f'  q{i}: search(query:$q{i}, type:ISSUE) {{ issueCount }}'
        for i in range(len(searches))
    )
    return f"query({declarations}) {{\n{fields}\n}}"


def request_counts(client, token, searches):
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "User-Agent": "Vulnexus-maintenance-model"}
    query = graph_query(searches)
    variables = {f"q{i}": search for i, search in enumerate(searches)}
    for attempt in range(8):
        response = client.post(GRAPHQL, json={"query": query, "variables": variables}, headers=headers)
        payload = response.json() if response.content else {}
        errors = payload.get("errors") or []
        error_text = str(errors).lower()
        limited = (response.status_code == 429 or
                   (response.status_code == 403 and
                    (response.headers.get("X-RateLimit-Remaining") == "0" or
                     response.headers.get("Retry-After") is not None)) or
                   "rate limit" in error_text or "secondary rate" in error_text)
        if limited:
            retry_after = response.headers.get("Retry-After")
            reset = response.headers.get("X-RateLimit-Reset")
            delay = (int(retry_after) + 1 if retry_after else
                     max(1, int(reset) - int(time.time()) + 2) if reset and
                     response.headers.get("X-RateLimit-Remaining") == "0" else
                     min(60 * (attempt + 1), 300))
            time.sleep(delay)
            continue
        response.raise_for_status()
        if errors:
            raise RuntimeError(str(errors)[:500])
        data = payload.get("data") or {}
        return [int(data[f"q{i}"]["issueCount"]) for i in range(len(searches))]
    raise RuntimeError("GitHub rate limit persisted after retries")


def release_search(repo, release_at):
    end = release_at - timedelta(seconds=1)
    start = release_at - timedelta(days=30) + timedelta(seconds=1)
    return f"repo:{repo} is:pr is:merged merged:{search_datetime(start)}..{search_datetime(end)}"


def feature_for_window(client, token, repo, releases, start, end):
    events = [(version, published) for version, published in releases if start < published <= end]
    if not events:
        return {"release_pr_follow_rate_12m": 0.0,
                "releases_observed_12m": 0,
                "releases_preceded_by_merged_pr_12m": 0}
    queries = [release_search(repo, published) for _, published in events]
    matched = 0
    for offset in range(0, len(queries), BATCH_SEARCHES):
        counts = request_counts(client, token, queries[offset:offset + BATCH_SEARCHES])
        matched += sum(count > 0 for count in counts)
    return {"release_pr_follow_rate_12m": matched / len(events),
            "releases_observed_12m": len(events),
            "releases_preceded_by_merged_pr_12m": matched}


def collect(package, repo, releases, token, windows):
    owner_repo = repo.removeprefix("git+").removesuffix(".git").rstrip("/")
    owner_repo = owner_repo.rsplit("github.com/", 1)[-1] if "github.com/" in owner_repo else owner_repo
    owner_repo = owner_repo.removeprefix("https://").removeprefix("http://")
    if owner_repo.count("/") != 1:
        return {"package": package, "repository": repo, "error": "Unrecognized GitHub repository reference"}
    try:
        with httpx.Client(timeout=45, follow_redirects=True) as client:
            early = feature_for_window(client, token, owner_repo, releases, *windows["early"])
            train = feature_for_window(client, token, owner_repo, releases, *windows["train"])
            test = feature_for_window(client, token, owner_repo, releases, *windows["test"])
        return {"package": package, "repository": owner_repo,
                "early_features": early, "train_features": train, "test_features": test,
                "t_early": windows["early"][1].isoformat(),
                "t_train": windows["train"][1].isoformat(),
                "t_test": windows["test"][1].isoformat()}
    except Exception as exc:
        return {"package": package, "repository": owner_repo, "error": str(exc)[:500]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, help="Collect a sorted subset for a small run")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    token = load_github_token(ROOT)
    if not token:
        raise SystemExit("Set GITHUB_TOKEN in the environment or project .env before collecting PR release links.")
    info, windows, packages, repos = load_input()
    names = sorted(set(packages) & set(repos))
    if args.limit:
        names = names[:args.limit]

    window_train = windows["train"][1].isoformat(timespec="seconds")
    window_test = windows["test"][1].isoformat(timespec="seconds")
    window_early = windows["early"][1].isoformat(timespec="seconds")

    def same_windows(row):
        return (row.get("t_early") == window_early and
                row.get("t_train") == window_train and row.get("t_test") == window_test)

    records = {}
    legacy_records = {}
    if OUT.exists():
        with gzip.open(OUT, "rt", encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if same_windows(row):
                    records[row["package"]] = row
                else:
                    legacy_records[row["package"]] = row
    # A plain JSONL checkpoint survives an interrupted gzip write. Ignore a
    # possibly truncated final line after a sudden power loss.
    if CHECKPOINT.exists():
        with CHECKPOINT.open("r", encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if same_windows(row):
                    records[row["package"]] = row

    already_collected = sum(name in records and not records[name].get("error") for name in names)
    todo = [name for name in names if name not in records or records[name].get("error")]
    errors = 0
    with CHECKPOINT.open("a", encoding="utf-8", buffering=1) as checkpoint, \
            ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(collect, name, repos[name], packages[name], token, windows) for name in todo]
        for i, future in enumerate(as_completed(futures), 1):
            row = future.result()
            records[row["package"]] = row
            errors += bool(row.get("error"))
            checkpoint.write(json.dumps(row, separators=(",", ":")) + "\n")
            checkpoint.flush()
            if i % 25 == 0:
                os.fsync(checkpoint.fileno())
            if i % 100 == 0:
                print(f"{i}/{len(todo)} packages resumed or collected", flush=True)

    temp = OUT.with_suffix(OUT.suffix + ".tmp")
    with gzip.open(temp, "wt", encoding="utf-8") as stream:
        for row in records.values():
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")
        # A --limit run should not discard old package records outside its scope.
        # A full run will replace every eligible package with the new-window schema.
        for package, row in legacy_records.items():
            if package not in records:
                stream.write(json.dumps(row, separators=(",", ":")) + "\n")
    temp.replace(OUT)
    successful = sum(not row.get("error") for row in records.values())
    print(json.dumps({"packages": len(names), "already_collected": already_collected,
                      "retried_or_new": len(todo), "successful_records": successful,
                      "errors_this_run": errors, "output": str(OUT),
                      "checkpoint": str(CHECKPOINT)}))


if __name__ == "__main__":
    main()

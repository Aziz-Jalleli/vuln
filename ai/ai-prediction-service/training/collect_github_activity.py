#!/usr/bin/env python3
"""Collect point-in-time GitHub commit activity for npm packages.

Requires GITHUB_TOKEN (a fine-grained token with public repository read access).
The collector records commit counts and latest commit dates in three feature
windows and their following label windows, derived from dataset_info.json.

Usage: python training/collect_github_activity.py [--limit 100]
"""
import argparse
import gzip
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from github_auth import load_github_token
except ModuleNotFoundError:
    from training.github_auth import load_github_token
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "data" / "npm_release_history.jsonl.gz"
INFO = ROOT / "data" / "dataset_info.json"
OUT = ROOT / "data" / "github_activity.jsonl.gz"
GRAPHQL = "https://api.github.com/graphql"

QUERY = """
query($owner:String!, $name:String!, $earlyFrom:GitTimestamp!, $earlyAt:GitTimestamp!,
      $earlyRecentFrom:GitTimestamp!, $earlyPriorFrom:GitTimestamp!,
      $trainFrom:GitTimestamp!, $trainAt:GitTimestamp!,
      $trainRecentFrom:GitTimestamp!, $trainPriorFrom:GitTimestamp!,
      $trainAfter:GitTimestamp!, $testAt:GitTimestamp!, $testRecentFrom:GitTimestamp!,
      $testPriorFrom:GitTimestamp!, $testTo:GitTimestamp!) {
  repository(owner:$owner, name:$name) {
    defaultBranchRef { target { ... on Commit {
      earlyFeature: history(since:$earlyFrom, until:$earlyAt, first:1) {
        totalCount edges { node { committedDate } }
      }
      earlyRecent: history(since:$earlyRecentFrom, until:$earlyAt, first:1) { totalCount }
      earlyPrior: history(since:$earlyPriorFrom, until:$earlyRecentFrom, first:1) { totalCount }
      earlyLatest: history(until:$earlyAt, first:1) {
        edges { node { committedDate } }
      }
      trainFeature: history(since:$trainFrom, until:$trainAt, first:1) {
        totalCount edges { node { committedDate } }
      }
      trainRecent: history(since:$trainRecentFrom, until:$trainAt, first:1) { totalCount }
      trainPrior: history(since:$trainPriorFrom, until:$trainRecentFrom, first:1) { totalCount }
      trainLatest: history(until:$trainAt, first:1) {
        edges { node { committedDate } }
      }
      sharedWindow: history(since:$trainAfter, until:$testAt, first:1) {
        totalCount edges { node { committedDate } }
      }
      testRecent: history(since:$testRecentFrom, until:$testAt, first:1) { totalCount }
      testPrior: history(since:$testPriorFrom, until:$testRecentFrom, first:1) { totalCount }
      testLatest: history(until:$testAt, first:1) {
        edges { node { committedDate } }
      }
      testOutcome: history(since:$testAt, until:$testTo, first:1) { totalCount }
    } } }
  }
}
"""


def github_repo(package_name, client, repository_hint=None):
    if repository_hint:
        return repository_hint
    url = "https://registry.npmjs.org/" + quote(package_name, safe="@")
    response = client.get(url)
    response.raise_for_status()
    repo_metadata = response.json().get("repository") or ""
    repo = repo_metadata.get("url", "") if isinstance(repo_metadata, dict) else repo_metadata
    repo = str(repo).strip().removeprefix("git+")
    match = re.search(r"(?:github\.com[:/])([^/#]+/[^/#]+)", repo, re.IGNORECASE)
    return match.group(1).removesuffix(".git") if match else None


def iso(value):
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def collect(item, token, windows, repository_hint=None, allow_registry_lookup=True):
    name = item
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "User-Agent": "Vulnexus-maintenance-model"}
    record = {"package": name}
    try:
        with httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": headers["User-Agent"]}) as client:
            repo = repository_hint or (github_repo(name, client) if allow_registry_lookup else None)
        if not repo:
            return {**record, "error": "No GitHub repository URL in package metadata"}
        owner, project = repo.split("/", 1)
        variables = {"owner": owner, "name": project}
        variables.update({
            "earlyFrom": iso(windows["early"][0]),
            "earlyAt": iso(windows["early"][1]),
            "earlyRecentFrom": iso(windows["early"][1] - timedelta(days=183)),
            "earlyPriorFrom": iso(windows["early"][1] - timedelta(days=365)),
            "trainFrom": iso(windows["train"][0]),
            "trainAt": iso(windows["train"][1]),
            "trainRecentFrom": iso(windows["train"][1] - timedelta(days=183)),
            "trainPriorFrom": iso(windows["train"][1] - timedelta(days=365)),
            "trainAfter": iso(windows["train"][1] + timedelta(seconds=1)),
            "testAt": iso(windows["test"][1]),
            "testRecentFrom": iso(windows["test"][1] - timedelta(days=183)),
            "testPriorFrom": iso(windows["test"][1] - timedelta(days=365)),
            "testTo": iso(windows["test"][2]),
        })
        payload = None
        for attempt in range(8):
            with httpx.Client(timeout=45, follow_redirects=True, headers=headers) as client:
                response = client.post(GRAPHQL, json={"query": QUERY, "variables": variables})
            payload = response.json() if response.content else {}
            error_text = str(payload.get("errors", "")).lower()
            limited = (response.status_code == 429 or
                       (response.status_code == 403 and
                        (response.headers.get("X-RateLimit-Remaining") == "0" or
                         response.headers.get("Retry-After") is not None)) or
                       "rate limit" in error_text or "secondary rate" in error_text)
            if limited:
                retry_after = response.headers.get("Retry-After")
                reset = response.headers.get("X-RateLimit-Reset")
                if retry_after:
                    delay = int(retry_after) + 1
                elif reset and response.headers.get("X-RateLimit-Remaining") == "0":
                    delay = max(1, int(reset) - int(time.time()) + 2)
                else:
                    delay = min(60 * (attempt + 1), 300)
                time.sleep(delay)
                continue
            response.raise_for_status()
            break
        else:
            return {**record, "repository": repo, "error": "GitHub rate limit persisted after retries"}
        if payload.get("errors"):
            return {**record, "repository": repo, "error": str(payload["errors"])[:500]}
        repository = payload.get("data", {}).get("repository")
        target = (repository or {}).get("defaultBranchRef", {}).get("target")
        if not target:
            return {**record, "repository": repo, "error": "Repository or default branch unavailable"}

        def metrics(prefix, at, history_key=None):
            history = target.get(history_key or prefix + "Feature") or {}
            latest = (target.get(prefix + "Latest", {}).get("edges") or [])
            latest_date = latest[0]["node"]["committedDate"] if latest else None
            days = None
            if latest_date:
                latest_dt = datetime.fromisoformat(latest_date.replace("Z", "+00:00"))
                days = max(0.0, (at - latest_dt).total_seconds() / 86400)
            feature = {"commits_12m": int(history.get("totalCount", 0)), "days_since_last_commit": days}
            recent = target.get(prefix + "Recent") or {}
            prior = target.get(prefix + "Prior") or {}
            feature["commits_recent_6m"] = int(recent.get("totalCount", 0))
            feature["commits_prior_6m"] = int(prior.get("totalCount", 0))
            return feature

        return {
            "package": name, "repository": repo,
            "early_features": metrics("early", windows["early"][1]),
            "early_future_commits": int((target.get("trainFeature") or {}).get("totalCount", 0)),
            "train_features": metrics("train", windows["train"][1]),
            "train_future_commits": int((target.get("sharedWindow") or {}).get("totalCount", 0)),
            "test_features": metrics("test", windows["test"][1], "sharedWindow"),
            "test_future_commits": int((target.get("testOutcome") or {}).get("totalCount", 0)),
        }
    except Exception as exc:
        return {**record, "error": str(exc)[:500]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, help="Limit packages for a small collection run")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--ecosystem", choices=["npm", "maven"], default="npm")
    args = parser.parse_args()
    token = load_github_token(ROOT)
    if not token:
        raise SystemExit("Set GITHUB_TOKEN in the environment or project .env before collecting repository history.")
    info = json.loads(INFO.read_text(encoding="utf-8"))
    train_at = datetime.fromisoformat(info["t_train"]).replace(tzinfo=timezone.utc)
    test_at = datetime.fromisoformat(info["t_test"]).replace(tzinfo=timezone.utc)
    collected = datetime.fromisoformat(info["collected_at"]).replace(tzinfo=timezone.utc)
    early_at = train_at - timedelta(days=365)
    windows = {
        "early": (early_at - timedelta(days=365) + timedelta(seconds=1), early_at,
                  early_at + timedelta(days=365)),
        "train": (train_at - timedelta(days=365) + timedelta(seconds=1), train_at,
                  train_at + timedelta(days=365)),
        "test": (test_at - timedelta(days=365) + timedelta(seconds=1), test_at, collected),
    }
    history_path = ROOT / "data" / ("npm_release_history.jsonl.gz" if args.ecosystem == "npm"
                                    else "maven_release_history.jsonl.gz")
    output_path = OUT if args.ecosystem == "npm" else ROOT / "data" / "github_activity_maven.jsonl.gz"
    with gzip.open(history_path, "rt", encoding="utf-8") as stream:
        history_rows = [json.loads(line) for line in stream]
    repo_hints = {row["name"]: row.get("repository") for row in history_rows if not row.get("error")}
    names = sorted(repo_hints)
    if args.limit:
        names = names[:args.limit]
    existing = {}
    if output_path.exists():
        with gzip.open(output_path, "rt", encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if not row.get("error"):
                    existing[row["package"]] = row
    required_activity = {"commits_recent_6m", "commits_prior_6m"}
    todo = [name for name in names if name not in existing or
            not required_activity.issubset(existing[name].get("early_features", {}))]
    temp = output_path.with_suffix(output_path.suffix + ".tmp")
    todo_set = set(todo)
    with gzip.open(temp, "wt", encoding="utf-8") as stream, \
            ThreadPoolExecutor(max_workers=args.workers) as pool:
        for name, row in existing.items():
            if name not in todo_set:
                stream.write(json.dumps(row, separators=(",", ":")) + "\n")
        futures = [pool.submit(collect, name, token, windows, repo_hints.get(name), args.ecosystem == "npm")
                   for name in todo]
        for i, future in enumerate(as_completed(futures), 1):
            stream.write(json.dumps(future.result(), separators=(",", ":")) + "\n")
            if i % 100 == 0:
                print(f"{i}/{len(todo)} nouveaux paquets", flush=True)
    temp.replace(output_path)
    print(json.dumps({"packages": len(names), "output": str(output_path)}))


if __name__ == "__main__":
    main()

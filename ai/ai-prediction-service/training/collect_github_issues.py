#!/usr/bin/env python3
"""Collect historical issue creation/closure counts and status observations.

Requires GITHUB_TOKEN. Uses repository issue searches with date qualifiers,
records current archived/deprecated status as an observed snapshot, and never
labels historical rows from the current status alone.

Usage: python training/collect_github_issues.py [--limit 50] [--workers 2]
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
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parent.parent
INFO = ROOT / "data" / "dataset_info.json"
HISTORY = ROOT / "data" / "npm_release_history.jsonl.gz"
GITHUB_ACTIVITY = ROOT / "data" / "github_activity.jsonl.gz"
OUT = ROOT / "data" / "github_issues.jsonl.gz"
STATUS = ROOT / "data" / "maintenance_status_snapshots.jsonl"
GRAPHQL = "https://api.github.com/graphql"

QUERY = """
query($owner:String!, $name:String!, $earlyOpen:String!, $earlyClosed:String!,
      $earlyPRMerged:String!, $trainOpen:String!, $trainClosed:String!,
      $middleOpen:String!, $middleClosed:String!, $testOpen:String!, $testClosed:String!,
      $testFutureClosed:String!, $trainPRMerged:String!, $middlePRMerged:String!,
      $earlyOpenRecent:String!, $earlyOpenPrior:String!, $earlyClosedRecent:String!, $earlyClosedPrior:String!,
      $earlyPRRecent:String!, $earlyPRPrior:String!, $trainOpenRecent:String!, $trainOpenPrior:String!,
      $trainClosedRecent:String!, $trainClosedPrior:String!, $trainPRRecent:String!, $trainPRPrior:String!,
      $testOpenRecent:String!, $testOpenPrior:String!, $testClosedRecent:String!, $testClosedPrior:String!,
      $testPRRecent:String!, $testPRPrior:String!) {
  repository(owner:$owner, name:$name) {
    isArchived
  }
    earlyOpened: search(query:$earlyOpen, type:ISSUE) { issueCount }
    earlyClosed: search(query:$earlyClosed, type:ISSUE) { issueCount }
    earlyPRMerged: search(query:$earlyPRMerged, type:ISSUE) { issueCount }
    earlyOpenedRecent: search(query:$earlyOpenRecent, type:ISSUE) { issueCount }
    earlyOpenedPrior: search(query:$earlyOpenPrior, type:ISSUE) { issueCount }
    earlyClosedRecent: search(query:$earlyClosedRecent, type:ISSUE) { issueCount }
    earlyClosedPrior: search(query:$earlyClosedPrior, type:ISSUE) { issueCount }
    earlyPRRecent: search(query:$earlyPRRecent, type:ISSUE) { issueCount }
    earlyPRPrior: search(query:$earlyPRPrior, type:ISSUE) { issueCount }
    trainOpened: search(query:$trainOpen, type:ISSUE) { issueCount }
  trainClosed: search(query:$trainClosed, type:ISSUE) { issueCount }
  middleOpened: search(query:$middleOpen, type:ISSUE) { issueCount }
  middleClosed: search(query:$middleClosed, type:ISSUE) { issueCount }
  testOpened: search(query:$testOpen, type:ISSUE) { issueCount }
  testClosed: search(query:$testClosed, type:ISSUE) { issueCount }
  testFutureClosed: search(query:$testFutureClosed, type:ISSUE) { issueCount }
  trainPRMerged: search(query:$trainPRMerged, type:ISSUE) { issueCount }
  trainOpenedRecent: search(query:$trainOpenRecent, type:ISSUE) { issueCount }
  trainOpenedPrior: search(query:$trainOpenPrior, type:ISSUE) { issueCount }
  trainClosedRecent: search(query:$trainClosedRecent, type:ISSUE) { issueCount }
  trainClosedPrior: search(query:$trainClosedPrior, type:ISSUE) { issueCount }
  trainPRRecent: search(query:$trainPRRecent, type:ISSUE) { issueCount }
  trainPRPrior: search(query:$trainPRPrior, type:ISSUE) { issueCount }
  middlePRMerged: search(query:$middlePRMerged, type:ISSUE) { issueCount }
  testOpenedRecent: search(query:$testOpenRecent, type:ISSUE) { issueCount }
  testOpenedPrior: search(query:$testOpenPrior, type:ISSUE) { issueCount }
  testClosedRecent: search(query:$testClosedRecent, type:ISSUE) { issueCount }
  testClosedPrior: search(query:$testClosedPrior, type:ISSUE) { issueCount }
  testPRRecent: search(query:$testPRRecent, type:ISSUE) { issueCount }
  testPRPrior: search(query:$testPRPrior, type:ISSUE) { issueCount }
}
"""


def day(value):
    return value.date().isoformat()


def load_rows(history_path=HISTORY, activity_path=GITHUB_ACTIVITY):
    packages = set()
    with gzip.open(history_path, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if not row.get("error"):
                packages.add(row["name"])
    repos = {}
    with gzip.open(activity_path, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row.get("repository") and not row.get("error"):
                repos[row["package"]] = row["repository"]
    return packages, repos


def current_deprecation(package):
    url = "https://registry.npmjs.org/" + quote(package, safe="@")
    try:
        with httpx.Client(timeout=30, follow_redirects=True,
                          headers={"User-Agent": "Vulnexus-maintenance-model"}) as client:
            response = client.get(url)
        response.raise_for_status()
        metadata = response.json()
        latest = (metadata.get("dist-tags") or {}).get("latest")
        version = (metadata.get("versions") or {}).get(latest, {})
        return bool(version.get("deprecated"))
    except Exception:
        return None


def collect(package, repo, token, windows, ecosystem="npm"):
    owner, name = repo.split("/", 1)
    train_start, train_at, _ = windows["train"]
    early_start, early_at, _ = windows["early"]
    test_start, test_at, test_end = windows["test"]
    middle_start = train_at + timedelta(days=1)
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "User-Agent": "Vulnexus-maintenance-model"}
    deprecated = current_deprecation(package) if ecosystem == "npm" else None
    variables = {
        "owner": owner, "name": name,
        "earlyOpen": f"repo:{repo} is:issue created:{day(early_start)}..{day(early_at)}",
        "earlyClosed": f"repo:{repo} is:issue closed:{day(early_start)}..{day(early_at)}",
        "earlyPRMerged": f"repo:{repo} is:pr is:merged merged:{day(early_start)}..{day(early_at)}",
        "trainOpen": f"repo:{repo} is:issue created:{day(train_start)}..{day(train_at)}",
        "trainClosed": f"repo:{repo} is:issue closed:{day(train_start)}..{day(train_at)}",
        "middleOpen": f"repo:{repo} is:issue created:{day(middle_start)}..{day(test_at)}",
        "middleClosed": f"repo:{repo} is:issue closed:{day(middle_start)}..{day(test_at)}",
        "testOpen": f"repo:{repo} is:issue created:{day(test_start)}..{day(test_at)}",
        "testClosed": f"repo:{repo} is:issue closed:{day(test_start)}..{day(test_at)}",
        "testFutureClosed": f"repo:{repo} is:issue closed:{day(test_at + timedelta(days=1))}..{day(test_end)}",
        "trainPRMerged": f"repo:{repo} is:pr is:merged merged:{day(train_start)}..{day(train_at)}",
        "middlePRMerged": f"repo:{repo} is:pr is:merged merged:{day(middle_start)}..{day(test_at)}",
    }
    for prefix, at in (("early", early_at), ("train", train_at), ("test", test_at)):
        recent_start, prior_start = at - timedelta(days=183), at - timedelta(days=365)
        for metric, qualifier in (("Open", "is:issue created:"),
                                  ("Closed", "is:issue closed:"),
                                  ("PR", "is:pr is:merged merged:")):
            variables[f"{prefix}{metric}Recent"] = f"repo:{repo} {qualifier}{day(recent_start)}..{day(at)}"
            variables[f"{prefix}{metric}Prior"] = f"repo:{repo} {qualifier}{day(prior_start)}..{day(recent_start)}"
    try:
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
                delay = (int(retry_after) + 1 if retry_after else
                         max(1, int(reset) - int(time.time()) + 2) if reset and
                         response.headers.get("X-RateLimit-Remaining") == "0" else
                         min(60 * (attempt + 1), 300))
                time.sleep(delay)
                continue
            response.raise_for_status()
            break
        else:
            return {"package": package, "error": "GitHub rate limit persisted after retries"}
        if payload.get("errors"):
            return {"package": package, "error": str(payload["errors"])[:500]}
        data = payload.get("data") or {}
        repo_data = data.get("repository")
        if not repo_data:
            return {"package": package, "error": "GitHub repository unavailable"}
        train_features = {"issues_opened_12m": data["trainOpened"]["issueCount"],
                          "issues_closed_12m": data["trainClosed"]["issueCount"],
                          "prs_merged_12m": data["trainPRMerged"]["issueCount"]}
        shared = {"issues_opened_12m": data["middleOpened"]["issueCount"],
                  "issues_closed_12m": data["middleClosed"]["issueCount"],
                  "prs_merged_12m": data["middlePRMerged"]["issueCount"]}
        early_features = {"issues_opened_12m": data["earlyOpened"]["issueCount"],
                          "issues_closed_12m": data["earlyClosed"]["issueCount"],
                          "prs_merged_12m": data["earlyPRMerged"]["issueCount"]}
        def add_six_month_features(features, prefix):
            features.update({
                "issues_opened_recent_6m": int(data[prefix + "OpenedRecent"]["issueCount"]),
                "issues_opened_prior_6m": int(data[prefix + "OpenedPrior"]["issueCount"]),
                "issues_closed_recent_6m": int(data[prefix + "ClosedRecent"]["issueCount"]),
                "issues_closed_prior_6m": int(data[prefix + "ClosedPrior"]["issueCount"]),
                "prs_merged_recent_6m": int(data[prefix + "PRRecent"]["issueCount"]),
                "prs_merged_prior_6m": int(data[prefix + "PRPrior"]["issueCount"]),
            })
            return features
        early_features = add_six_month_features(early_features, "early")
        train_features = add_six_month_features(train_features, "train")
        shared = add_six_month_features(shared, "test")
        test_future_closed = data["testFutureClosed"]["issueCount"]
        return {
            "package": package, "repository": repo,
            "early_features": early_features,
            "early_future_issues_closed": int(data["trainClosed"]["issueCount"]),
            "train_features": train_features,
            "train_future_issues_closed": int(shared["issues_closed_12m"]),
            "test_features": shared,
            "test_future_issues_closed": int(test_future_closed),
            "status_snapshot": {"observed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "deprecated": deprecated,
                                "archived": bool(repo_data.get("isArchived", False))},
        }
    except Exception as exc:
        return {"package": package, "error": str(exc)[:500]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, help="Limit packages for a first run")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--ecosystem", choices=["npm", "maven"], default="npm")
    args = parser.parse_args()
    token = load_github_token(ROOT)
    if not token:
        raise SystemExit("Set GITHUB_TOKEN in the environment or project .env before collecting issue history.")
    info = json.loads(INFO.read_text(encoding="utf-8"))
    train_at = datetime.fromisoformat(info["t_train"]).replace(tzinfo=timezone.utc)
    test_at = datetime.fromisoformat(info["t_test"]).replace(tzinfo=timezone.utc)
    test_end = datetime.fromisoformat(info["collected_at"]).replace(tzinfo=timezone.utc)
    early_at = train_at - timedelta(days=365)
    windows = {
        "early": (early_at - timedelta(days=365) + timedelta(days=1), early_at,
                  train_at),
        "train": (train_at - timedelta(days=365) + timedelta(days=1), train_at,
                  train_at + timedelta(days=365)),
        "test": (test_at - timedelta(days=365) + timedelta(days=1), test_at, test_end),
    }
    if args.ecosystem == "maven":
        history_path = ROOT / "data" / "maven_release_history.jsonl.gz"
        activity_path = ROOT / "data" / "github_activity_maven.jsonl.gz"
        output_path = ROOT / "data" / "github_issues_maven.jsonl.gz"
        status_path = ROOT / "data" / "maintenance_status_snapshots_maven.jsonl"
    else:
        history_path, activity_path, output_path, status_path = HISTORY, GITHUB_ACTIVITY, OUT, STATUS
    packages, repos = load_rows(history_path, activity_path)
    names = sorted(packages.intersection(repos))
    if args.limit:
        names = names[:args.limit]
    temp = output_path.with_suffix(output_path.suffix + ".tmp")
    status_rows = []
    errors = 0
    with gzip.open(temp, "wt", encoding="utf-8") as stream, \
            ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(collect, name, repos[name], token, windows, args.ecosystem) for name in names]
        for i, future in enumerate(as_completed(futures), 1):
            row = future.result()
            errors += bool(row.get("error"))
            if row.get("status_snapshot"):
                status_rows.append({"package": row["package"], **row["status_snapshot"]})
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")
            if i % 100 == 0:
                print(f"{i}/{len(names)}", flush=True)
    temp.replace(output_path)

    seen = set()
    if status_path.exists():
        with status_path.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                seen.add((row["package"], row["observed_at"]))
    with status_path.open("a", encoding="utf-8") as stream:
        for row in status_rows:
            key = (row["package"], row["observed_at"])
            if key not in seen:
                stream.write(json.dumps(row, separators=(",", ":")) + "\n")
                seen.add(key)
    print(json.dumps({"packages": len(names), "errors": errors, "status_snapshots_added": len(status_rows),
                      "issues_output": str(output_path), "status_output": str(status_path)}))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Construit les jeux d'entraînement et de test à partir des historiques npm.

Trois instantanés, pour une validation DANS LE TEMPS :

    entraînement ancien : T_early = date de collecte - 36 mois
                          caractéristiques avant T_early, étiquette = 12 mois après T_early
    entraînement récent : T_train = date de collecte - 24 mois
                          caractéristiques avant T_train, étiquette = 12 mois après T_train
    test         : T_test  = date de collecte - 12 mois
                   caractéristiques avant T_test,  étiquette = 12 mois après T_test (jusqu'à la collecte)

Les étiquettes d'entraînement sont toutes connues AVANT T_test : le test porte donc
sur un futur que le modèle n'a jamais vu.

Usage : python3 training/build_dataset.py
"""
import gzip, json, sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.features import (FEATURE_NAMES, LABEL_WINDOW_DAYS, compute_features,  # noqa: E402
                          label_outcome, parse_iso)

HISTORY = ROOT / "data" / "npm_release_history.jsonl.gz"
GITHUB_HISTORY = ROOT / "data" / "github_activity.jsonl.gz"
GITHUB_ISSUES = ROOT / "data" / "github_issues.jsonl.gz"
GITHUB_RELEASE_PR_LINKS = ROOT / "data" / "github_release_pr_links.jsonl.gz"
STATUS_SNAPSHOTS = ROOT / "data" / "maintenance_status_snapshots.jsonl"
META = ROOT / "data" / "collection_meta.json"


def load_packages(collected_at):
    # Audit the raw feed, keep only successful, well-formed release rows, and
    # deduplicate by package name so retries cannot overweight a package.
    raw_count = fetch_errors = duplicate_records = invalid_release_rows = 0
    future_release_rows = duplicate_release_rows = empty_packages = 0
    unpublished_release_rows = 0
    errors_by_type = Counter()
    packages = {}
    with gzip.open(HISTORY, "rt", encoding="utf-8") as stream:
        for line in stream:
            raw_count += 1
            r = json.loads(line)
            if r.get("error"):
                fetch_errors += 1
                errors_by_type[str(r["error"])[:100]] += 1
                continue
            name = r.get("name")
            if not isinstance(name, str) or not name.strip():
                invalid_release_rows += 1
                continue
            if name in packages:
                duplicate_records += 1
                continue
            releases, seen = [], set()
            for item in r.get("releases") or []:
                try:
                    version, published = item
                    if not isinstance(published, str):
                        unpublished_release_rows += 1
                        continue
                    if not isinstance(version, str) or not version.strip():
                        invalid_release_rows += 1
                        continue
                    dt = parse_iso(published)
                except (TypeError, ValueError):
                    invalid_release_rows += 1
                    continue
                if dt > collected_at:
                    future_release_rows += 1
                    continue
                key = (version, dt)
                if key in seen:
                    duplicate_release_rows += 1
                    continue
                seen.add(key)
                releases.append((version, dt))
            if not releases:
                empty_packages += 1
                continue
            # The current npm deprecated flag has no event date and is excluded.
            packages[name] = {"name": name, "releases": releases}
    audit = {
        "raw_history_records": raw_count,
        "successful_unique_package_histories": len(packages),
        "npm_fetch_errors": fetch_errors,
        "npm_errors_by_type": dict(errors_by_type),
        "duplicate_successful_package_records": duplicate_records,
        "invalid_release_rows_excluded": invalid_release_rows,
        "unpublished_release_rows_ignored": unpublished_release_rows,
        "future_release_rows_excluded": future_release_rows,
        "duplicate_release_rows_excluded": duplicate_release_rows,
        "packages_without_valid_releases_excluded": empty_packages,
        "valid_release_rows": sum(len(p["releases"]) for p in packages.values()),
    }
    return list(packages.values()), audit


def load_github_activity():
    if not GITHUB_HISTORY.exists():
        return {}
    result = {}
    with gzip.open(GITHUB_HISTORY, "rt", encoding="utf-8") as stream:
        for line in stream:
            record = json.loads(line)
            if not record.get("error"):
                result[record["package"]] = record
    return result


def load_issue_activity():
    if not GITHUB_ISSUES.exists():
        return {}
    result = {}
    with gzip.open(GITHUB_ISSUES, "rt", encoding="utf-8") as stream:
        for line in stream:
            record = json.loads(line)
            if not record.get("error"):
                result[record["package"]] = record
    return result


def load_release_pr_links():
    if not GITHUB_RELEASE_PR_LINKS.exists():
        return {}
    result = {}
    with gzip.open(GITHUB_RELEASE_PR_LINKS, "rt", encoding="utf-8") as stream:
        for line in stream:
            record = json.loads(line)
            if not record.get("error"):
                result[record["package"]] = record
    return result


def audit_github_file(path, package_key):
    audit = {"records": 0, "successful_records": 0, "error_records": 0,
             "duplicate_successful_packages": 0}
    seen = set()
    if not path.exists():
        audit["missing_file"] = True
        return audit
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            audit["records"] += 1
            if row.get("error"):
                audit["error_records"] += 1
                continue
            audit["successful_records"] += 1
            name = row.get(package_key)
            if name in seen:
                audit["duplicate_successful_packages"] += 1
            seen.add(name)
    return audit


def normalize_repo(value):
    return str(value or "").strip().lower().removeprefix("git+").removesuffix(".git").rstrip("/")


def load_status_snapshots():
    result = {}
    if not STATUS_SNAPSHOTS.exists():
        return result
    with STATUS_SNAPSHOTS.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            row["observed_at"] = parse_iso(row["observed_at"])
            result.setdefault(row["package"], []).append(row)
    for rows in result.values():
        rows.sort(key=lambda row: row["observed_at"])
    return result


def status_changed_in_window(snapshots, package, status, start, end):
    """True only for observed False->True transitions inside the outcome window."""
    rows = snapshots.get(package, [])
    start, end = parse_iso(start.isoformat()), parse_iso(end.isoformat())
    for previous, current in zip(rows, rows[1:]):
        when = current["observed_at"]
        if (previous["observed_at"] <= start < when <= end and
                previous.get(status) is False and current.get(status) is True):
            return True
    return False


def build(pkgs, t, window_end, github_activity, github_issues, github_release_pr_links,
          status_snapshots, split):
    rows = []
    for p in pkgs:
        signals = github_activity.get(p["name"], {})
        issue_signals = github_issues.get(p["name"], {})
        release_pr_signals = github_release_pr_links.get(p["name"], {})
        feature_key = f"{split}_features"
        signal_features = {**(signals.get(feature_key) or {}),
                           **(issue_signals.get(feature_key) or {}),
                           **(release_pr_signals.get(feature_key) or {})}
        feats = compute_features(p["releases"], t, signal_features)
        if feats is None:  # le paquet n'existait pas encore à la date T
            continue
        future_commits = signals.get(f"{split}_future_commits")
        future_issues_closed = issue_signals.get(f"{split}_future_issues_closed")
        deprecated = status_changed_in_window(status_snapshots, p["name"], "deprecated", t, window_end)
        archived = status_changed_in_window(status_snapshots, p["name"], "archived", t, window_end)
        label = label_outcome(p["releases"], deprecated, t, window_end,
                              future_commits=future_commits, archived_in_window=archived,
                              future_issues_closed=future_issues_closed)
        # Keep training targets comparable: do not mix fully observed outcomes
        # with release-only proxy labels when GitHub outcome collection failed.
        if label is None:
            continue
        rows.append({"package": p["name"], "snapshot": split, **feats, "label": label})
    return pd.DataFrame(rows, columns=["package", "snapshot", *FEATURE_NAMES, "label"])


def main():
    collected = datetime.fromisoformat(json.load(open(META))["collected_at"]).replace(tzinfo=timezone.utc)
    w = timedelta(days=LABEL_WINDOW_DAYS)
    t_train, t_test = collected - 2 * w, collected - w
    t_early = t_train - w
    pkgs, npm_audit = load_packages(collected)
    github_activity = load_github_activity()
    github_issues = load_issue_activity()
    github_release_pr_links = load_release_pr_links()
    min_early_coverage = max(100, int(len(pkgs) * 0.5))
    early_coverage = {
        "commits": sum(bool(row.get("early_features")) for row in github_activity.values()),
        "issues": sum(bool(row.get("early_features")) for row in github_issues.values()),
        "release_pr_links": sum(bool(row.get("early_features")) for row in github_release_pr_links.values()),
    }
    if min(early_coverage.values()) < min_early_coverage:
        raise SystemExit(
            "Early historical window is not collected yet. Rerun collect_github_activity.py, "
            "collect_github_issues.py, and collect_release_pr_links.py first. "
            f"Current early coverage={early_coverage}; required minimum={min_early_coverage}."
        )
    github_commit_audit = audit_github_file(GITHUB_HISTORY, "package")
    github_issue_audit = audit_github_file(GITHUB_ISSUES, "package")
    github_release_pr_audit = audit_github_file(GITHUB_RELEASE_PR_LINKS, "package")
    status_snapshots = load_status_snapshots()

    early = build(pkgs, t_early, t_train, github_activity, github_issues,
                  github_release_pr_links, status_snapshots, "early")
    train_recent = build(pkgs, t_train, t_train + w, github_activity, github_issues,
                         github_release_pr_links, status_snapshots, "train")
    train = pd.concat([early, train_recent], ignore_index=True)
    test = build(pkgs, t_test, collected, github_activity, github_issues,
                 github_release_pr_links, status_snapshots, "test")
    candidates_train_early = sum(any(d <= t_early for _, d in p["releases"]) for p in pkgs)
    candidates_train_recent = sum(any(d <= t_train for _, d in p["releases"]) for p in pkgs)
    candidates_train = candidates_train_early + candidates_train_recent
    candidates_test = sum(any(d <= t_test for _, d in p["releases"]) for p in pkgs)
    train.to_csv(ROOT / "data" / "dataset_train.csv", index=False, encoding="utf-8")
    test.to_csv(ROOT / "data" / "dataset_test.csv", index=False, encoding="utf-8")

    github_train = int(train["commits_12m"].notna().sum())
    github_test = int(test["commits_12m"].notna().sum())
    issue_train = int(train["issues_opened_12m"].notna().sum())
    issue_test = int(test["issues_opened_12m"].notna().sum())
    merged_pr_train = int(train["prs_merged_12m"].notna().sum())
    merged_pr_test = int(test["prs_merged_12m"].notna().sum())
    release_pr_link_train = int(train["release_pr_follow_rate_12m"].notna().sum())
    release_pr_link_test = int(test["release_pr_follow_rate_12m"].notna().sum())
    early_future_names = [name for name, row in github_activity.items()
                          if row.get("early_future_commits") is not None]
    recent_future_names = [name for name, row in github_activity.items()
                           if row.get("train_future_commits") is not None]
    future_train = int(early["package"].isin(early_future_names).sum() +
                       train_recent["package"].isin(recent_future_names).sum())
    future_test = int(test["package"].isin(
        [name for name, row in github_activity.items() if row.get("test_future_commits") is not None]).sum())

    shared_github_names = set(github_activity) & set(github_issues)
    repo_mismatches = sum(
        normalize_repo(github_activity[name].get("repository")) != normalize_repo(github_issues[name].get("repository"))
        for name in shared_github_names
    )
    train_duplicate_packages = int(train.duplicated(["package", "snapshot"]).sum())
    test_duplicate_packages = int(test.duplicated(["package", "snapshot"]).sum())
    infinite_features = int(train[FEATURE_NAMES].apply(
        lambda column: column.isin([float("inf"), float("-inf")]).sum()).sum()
    ) + int(test[FEATURE_NAMES].apply(
        lambda column: column.isin([float("inf"), float("-inf")]).sum()).sum())

    checks = [
        {"name": "npm history has valid package rows", "status": "pass" if pkgs else "fail",
         "value": len(pkgs)},
        {"name": "npm fetch errors", "status": "pass" if not npm_audit["npm_fetch_errors"] else "warn",
         "value": npm_audit["npm_fetch_errors"]},
        {"name": "duplicate successful npm package records", "status": "pass" if not npm_audit["duplicate_successful_package_records"] else "warn",
         "value": npm_audit["duplicate_successful_package_records"]},
        {"name": "invalid release dates", "status": "pass" if not npm_audit["invalid_release_rows_excluded"] else "warn",
         "value": npm_audit["invalid_release_rows_excluded"]},
        {"name": "release rows beyond the temporal cutoff (excluded)", "status": "info",
         "value": npm_audit["future_release_rows_excluded"]},
        {"name": "GitHub commit collection gaps", "status": "pass" if not github_commit_audit["error_records"] else "warn",
         "value": github_commit_audit["error_records"]},
        {"name": "GitHub issue collection gaps", "status": "pass" if not github_issue_audit["error_records"] else "warn",
         "value": github_issue_audit["error_records"]},
        {"name": "merged pull request feature coverage", "status": "pass" if merged_pr_train == len(train) and merged_pr_test == len(test) else "warn",
         "value": {"train": merged_pr_train, "test": merged_pr_test}},
        {"name": "release-to-merged-PR link feature coverage", "status": "pass" if release_pr_link_train == len(train) and release_pr_link_test == len(test) else "warn",
         "value": {"train": release_pr_link_train, "test": release_pr_link_test}},
        {"name": "GitHub repository metadata agrees across collectors", "status": "pass" if not repo_mismatches else "warn",
         "value": {"compared": len(shared_github_names), "mismatches": repo_mismatches}},
        {"name": "one row per package and snapshot", "status": "pass" if not (train_duplicate_packages or test_duplicate_packages) else "fail",
         "value": {"train_duplicates": train_duplicate_packages, "test_duplicates": test_duplicate_packages}},
        {"name": "no infinite feature values", "status": "pass" if not infinite_features else "fail",
         "value": infinite_features},
        {"name": "all three labels present in test", "status": "pass" if set(test["label"]) == {"low", "medium", "high"} else "fail",
         "value": test["label"].value_counts().to_dict()},
    ]
    quality = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "overall": "fail" if any(item["status"] == "fail" for item in checks) else
                   "review" if any(item["status"] == "warn" for item in checks) else "pass",
        "checks": checks,
        "npm_history": npm_audit,
        "github_commit_collection": github_commit_audit,
        "github_issue_collection": github_issue_audit,
        "github_release_pr_link_collection": github_release_pr_audit,
        "github_repository_comparison": {"packages_compared": len(shared_github_names),
                                         "mismatches": repo_mismatches},
        "train_test": {"train_rows": len(train), "test_rows": len(test),
                       "train_label_distribution": train["label"].value_counts().to_dict(),
                       "train_label_distribution_by_snapshot": {
                           name: frame["label"].value_counts().to_dict()
                           for name, frame in [("early", early), ("train", train_recent)]},
                       "test_label_distribution": test["label"].value_counts().to_dict(),
                       "train_missing_feature_cells": int(train[FEATURE_NAMES].isna().sum().sum()),
                       "test_missing_feature_cells": int(test[FEATURE_NAMES].isna().sum().sum()),
                       "train_duplicate_packages": train_duplicate_packages,
                       "test_duplicate_packages": test_duplicate_packages,
                       "infinite_feature_values": infinite_features},
    }
    (ROOT / "data" / "data_quality.json").write_text(
        json.dumps(quality, indent=2) + "\n", encoding="utf-8")

    info = {
        "collected_at": collected.date().isoformat(),
        "t_early": t_early.date().isoformat(),
        "early_label_window_end": t_train.date().isoformat(),
        "t_train": t_train.date().isoformat(), "train_label_window_end": (t_train + w).date().isoformat(),
        "t_test": t_test.date().isoformat(), "test_label_window_end": collected.date().isoformat(),
        "n_train": len(train), "n_test": len(test),
        "n_train_early": len(early), "n_train_recent": len(train_recent),
        "label_distribution_train": train["label"].value_counts().to_dict(),
        "label_distribution_train_early": early["label"].value_counts().to_dict(),
        "label_distribution_train_recent": train_recent["label"].value_counts().to_dict(),
        "label_distribution_test": test["label"].value_counts().to_dict(),
        "github_signal_packages": int(sum(1 for r in github_activity.values() if not r.get("error"))),
        "github_feature_rows_train": github_train, "github_feature_rows_test": github_test,
        "github_label_rows_train": future_train, "github_label_rows_test": future_test,
        "github_issue_feature_rows_train": issue_train, "github_issue_feature_rows_test": issue_test,
        "github_merged_pr_feature_rows_train": merged_pr_train,
        "github_merged_pr_feature_rows_test": merged_pr_test,
        "github_release_pr_link_feature_rows_train": release_pr_link_train,
        "github_release_pr_link_feature_rows_test": release_pr_link_test,
        "dated_status_snapshots": sum(len(rows) for rows in status_snapshots.values()),
        "label_policy": "Labels describe observed package maintenance in the next 12 months: low=sustained published maintenance (2+ releases, or 1 release plus 12+ commits or 3+ issue closures); medium=repository activity without a release, or 1 release without sustained repository activity; high=no releases, commits, or issue closures, or a dated deprecation/archive transition. Current status is never backfilled. Rows without complete future GitHub commit and issue observations are excluded.",
        "excluded_unobserved_outcomes_train": candidates_train - len(train),
        "excluded_unobserved_outcomes_train_early": candidates_train_early - len(early),
        "excluded_unobserved_outcomes_train_recent": candidates_train_recent - len(train_recent),
        "excluded_unobserved_outcomes_test": candidates_test - len(test),
        "data_quality_overall": quality["overall"],
    }
    (ROOT / "data" / "dataset_info.json").write_text(
        json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()

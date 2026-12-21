#!/usr/bin/env python3
"""Rebuild the maintenance datasets with the v2 label policy (app.features.label_outcome_v2).

Reads ONLY local raw files (no network, no .env). Writes to data/v2/ so the v1 files are
never touched. Deterministic: rows sorted by (package, snapshot), no wall-clock values in
the dataset files, SHA-256 of every raw input recorded in dataset_info_v2.json.

Periods (T = prediction date; features use data <= T; outcomes use (T, T+365d]):
    early  : T_early = collected - 1095d   -> data/v2/dataset_train.csv       (training)
    train  : T_train = collected -  730d   -> data/v2/dataset_validation.csv  (validation)
    test   : T_test  = collected -  365d   -> data/v2/dataset_test.csv        (diagnostic holdout)

Usage:
    python3 training/build_dataset_v2.py [--data-dir data] [--out-dir data/v2] [--force]
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import sys
import tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.features import (EXTRA_RELEASE_FEATURES, FEATURE_NAMES, compute_extra_features, LABEL_POLICY_V2_TEXT, LABEL_POLICY_VERSION, LABEL_WINDOW_DAYS,  # noqa: E402
                          LABELS_V2, OUTCOME_COLUMNS, compute_features, label_outcome, label_outcome_v2,
                          parse_iso)

SPLIT_FILES = {"early": "dataset_train.csv", "train": "dataset_validation.csv", "test": "dataset_test.csv"}
# Raw inputs per ecosystem (Maven has no release->PR link collection: that feature stays missing, and it is not
# used by the serving profile anyway).
ECOSYSTEMS = {
    "npm": {"history": "npm_release_history.jsonl.gz", "activity": "github_activity.jsonl.gz",
            "issues": "github_issues.jsonl.gz", "links": "github_release_pr_links.jsonl.gz",
            "status": "maintenance_status_snapshots.jsonl", "out": "v2"},
    "maven": {"history": "maven_release_history.jsonl.gz", "activity": "github_activity_maven.jsonl.gz",
              "issues": "github_issues_maven.jsonl.gz", "links": None,
              "status": "maintenance_status_snapshots_maven.jsonl", "out": "v2_maven"},
}
COLUMNS = ["package", "repository", "snapshot", *FEATURE_NAMES, *EXTRA_RELEASE_FEATURES, *OUTCOME_COLUMNS]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_jsonl(path: Path):
    if not path.exists():
        return
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def load_packages(data_dir: Path, collected: datetime, history_file: str = "npm_release_history.jsonl.gz"):
    audit = Counter()
    packages, repos = {}, {}
    for row in read_jsonl(data_dir / history_file):
        audit["raw_records"] += 1
        if row.get("error"):
            audit["fetch_errors"] += 1
            continue
        name = row.get("name")
        if not isinstance(name, str) or not name.strip():
            audit["invalid_name"] += 1
            continue
        if name in packages:
            audit["duplicate_records"] += 1
            continue
        releases, seen = [], set()
        for item in row.get("releases") or []:
            try:
                version, published = item
                if not isinstance(published, str):
                    audit["unpublished_release_rows"] += 1
                    continue
                if not isinstance(version, str) or not version.strip():
                    audit["invalid_release_rows"] += 1
                    continue
                when = parse_iso(published)
            except (TypeError, ValueError):
                audit["invalid_release_rows"] += 1
                continue
            if when > collected:
                audit["future_release_rows"] += 1
                continue
            if (version, when) in seen:
                audit["duplicate_release_rows"] += 1
                continue
            seen.add((version, when))
            releases.append((version, when))
        if not releases:
            audit["no_valid_release_packages"] += 1
            continue
        packages[name] = releases
        if isinstance(row.get("repository"), str):
            repos[name] = row["repository"]
    audit["packages"] = len(packages)
    return packages, dict(audit), repos


def load_by_package(path: Path):
    records, errors = {}, 0
    for row in read_jsonl(path):
        if row.get("error"):
            errors += 1
            continue
        records[row["package"]] = row
    return records, errors


def status_transition(snapshots, package, field, start, end):
    """Audit only: observed False->True transition with previous <= start < current <= end."""
    rows = snapshots.get(package, [])
    for before, after in zip(rows, rows[1:]):
        if (before["observed_at"] <= start < after["observed_at"] <= end
                and before.get(field) is False and after.get(field) is True):
            return True
    return False


def build_rows(packages, split, t, window_end, activity, issues, pr_links, statuses, ecosystem="npm", repos=None):
    repos = repos or {}
    rows, audit_pairs, reasons = [], [], Counter()
    for name in sorted(packages):
        releases = packages[name]
        github, issue, link = activity.get(name, {}), issues.get(name, {}), pr_links.get(name, {})
        key = f"{split}_features"
        signal = {**(github.get(key) or {}), **(issue.get(key) or {}), **(link.get(key) or {})}
        feats = compute_features(releases, t, signal, ecosystem)
        if feats is None:
            reasons["no_release_before_T"] += 1
            continue
        commits = github.get(f"{split}_future_commits")
        closed = issue.get(f"{split}_future_issues_closed")
        out = label_outcome_v2(releases, t, window_end, future_commits=commits, ecosystem=ecosystem)
        out["future_issues_closed"] = None if closed is None else int(closed)
        if not github:
            reasons["no_github_activity_record"] += 1
        elif commits is None:
            reasons["no_future_commit_observation"] += 1
        if out["y_class"] is None:
            reasons["y_class_null_kept_for_binary_target"] += 1
        repository = github.get("repository") or issue.get("repository") or repos.get(name) or ""
        extra = compute_extra_features(releases, t, ecosystem)
        rows.append({"package": name, "repository": repository.lower(), "snapshot": split, **feats, **extra, **out})
        deprecated = status_transition(statuses, name, "deprecated", t, window_end)
        archived = status_transition(statuses, name, "archived", t, window_end)
        v1 = label_outcome(releases, deprecated, t, window_end, future_commits=commits,
                           archived_in_window=archived, future_issues_closed=closed)
        audit_pairs.append({"v1": v1, "v2": out["y_class"], "status_event": bool(deprecated or archived)})
    return pd.DataFrame(rows, columns=COLUMNS), audit_pairs, dict(reasons)


def summarize(frame: pd.DataFrame) -> dict:
    return {
        "rows": int(len(frame)),
        "packages": int(frame["package"].nunique()),
        "repositories": int((frame["repository"] != "").sum() and frame.loc[frame["repository"] != "", "repository"].nunique()),
        "y_release_stop": {str(k): int(v) for k, v in frame["y_release_stop"].value_counts().sort_index().items()},
        "y_class": {k: int(frame["y_class"].eq(k).sum()) for k in LABELS_V2},
        "y_class_null": int(frame["y_class"].isna().sum()),
        "rows_with_github_features": int(frame["commits_12m"].notna().sum()),
        "missing_feature_cells": int(frame[FEATURE_NAMES].isna().sum().sum()),
        "infinite_feature_cells": int(frame[[*FEATURE_NAMES, *EXTRA_RELEASE_FEATURES]].isin([float("inf"), float("-inf")]).sum().sum()),
        "duplicate_package_snapshot": int(frame.duplicated(["package", "snapshot"]).sum()),
    }


def build_all(data_dir: Path, out_dir: Path, force: bool = False, ecosystem: str = "npm") -> dict:
    cfg = ECOSYSTEMS[ecosystem]
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()) and not force:
        raise SystemExit(f"{out_dir} is not empty; refusing to overwrite without --force "
                         "(archive it first).")
    meta_file = data_dir / "collection_meta.json"
    if ecosystem == "maven":
        meta_file = data_dir / "maven_collection_meta.json"
        if not meta_file.exists():
            raise SystemExit("data/maven_collection_meta.json is missing: the Maven history must be (re)collected with "
                             "training/collect_maven_refresh.py, which records its collection date. Refusing to reuse "
                             "the npm date (the old Maven file was incomplete after mid-2025).")
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    collected = datetime.fromisoformat(meta["collected_at"]).replace(tzinfo=timezone.utc)
    w = timedelta(days=LABEL_WINDOW_DAYS)
    t_train, t_test = collected - 2 * w, collected - w
    t_early = t_train - w
    periods = {"early": (t_early, t_train), "train": (t_train, t_train + w), "test": (t_test, collected)}

    packages, npm_audit, repos = load_packages(data_dir, collected, cfg["history"])
    activity, activity_errors = load_by_package(data_dir / cfg["activity"])
    issues, issue_errors = load_by_package(data_dir / cfg["issues"])
    pr_links, link_errors = load_by_package(data_dir / cfg["links"]) if cfg["links"] else ({}, 0)
    statuses = {}
    for row in read_jsonl(data_dir / cfg["status"]):
        row["observed_at"] = parse_iso(row["observed_at"])
        statuses.setdefault(row["package"], []).append(row)
    for rows in statuses.values():
        rows.sort(key=lambda r: r["observed_at"])

    frames, exclusions, crosstabs = {}, {}, {}
    for split, (t, end) in periods.items():
        frames[split], pairs, exclusions[split] = build_rows(
            packages, split, t, end, activity, issues, pr_links, statuses, ecosystem, repos)
        both = Counter((p["v1"] or "excluded_in_v1", p["v2"] or "null_in_v2") for p in pairs)
        crosstabs[split] = {f"v1={a}|v2={b}": n for (a, b), n in sorted(both.items())}
        crosstabs[split]["rows_with_status_event"] = sum(p["status_event"] for p in pairs)

    info = {
        "ecosystem": ecosystem,
        "label_policy_version": LABEL_POLICY_VERSION,
        "label_policy": LABEL_POLICY_V2_TEXT + (" Maven: pre-releases are recognised by qualifier words (alpha, beta, rc, cr, M1, "
                                                "snapshot, ...), not by semver." if ecosystem == "maven" else ""),
        "collected_at": collected.date().isoformat(),
        "periods": {s: {"T": t.date().isoformat(), "outcome_window_end": e.date().isoformat(),
                        "file": SPLIT_FILES[s]} for s, (t, e) in periods.items()},
        "roles": {"early": "training", "train": "validation (model selection)",
                  "test": "diagnostic holdout (inspected in earlier experiments; not pristine)"},
        "splits": {s: summarize(f) for s, f in frames.items()},
        "exclusions_by_reason": exclusions,
        "npm_history_audit": npm_audit,
        "collection_errors": {"github_activity": activity_errors, "github_issues": issue_errors,
                              "release_pr_links": link_errors},
        "label_changes_v1_to_v2": crosstabs,
        "dated_status_snapshots": sum(len(r) for r in statuses.values()),
        "input_sha256": {name: sha256(data_dir / name) for name in [v for k, v in cfg.items() if k != "out" and v]
                         + [meta_file.name] if (data_dir / name).exists()},
        "outcome_columns_not_features": OUTCOME_COLUMNS,
        "feature_names": FEATURE_NAMES, "extra_release_feature_names": EXTRA_RELEASE_FEATURES,
    }
    for split, frame in frames.items():
        assert not frame.duplicated(["package", "snapshot"]).any(), "duplicate package/snapshot"
        assert frame[[*FEATURE_NAMES, *EXTRA_RELEASE_FEATURES]].isin([float("inf"), float("-inf")]).sum().sum() == 0

    # Atomic publish: write everything to a temp dir on the same filesystem, then move.
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".v2_build_", dir=out_dir.parent))
    try:
        for split, frame in frames.items():
            frame.to_csv(tmp / SPLIT_FILES[split], index=False, encoding="utf-8", lineterminator="\n")
        (tmp / "dataset_info_v2.json").write_text(
            json.dumps(info, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        out_dir.mkdir(parents=True, exist_ok=True)
        for item in sorted(tmp.iterdir()):
            os.replace(item, out_dir / item.name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return info


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--ecosystem", choices=sorted(ECOSYSTEMS), default="npm")
    parser.add_argument("--out-dir", type=Path, default=None, help="default: data/v2 (npm) or data/v2_maven")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    info = build_all(args.data_dir, args.out_dir or ROOT / "data" / ECOSYSTEMS[args.ecosystem]["out"], args.force, args.ecosystem)
    print(json.dumps({k: info[k] for k in ("ecosystem", "label_policy_version", "splits", "exclusions_by_reason")}, indent=2))


if __name__ == "__main__":
    main()

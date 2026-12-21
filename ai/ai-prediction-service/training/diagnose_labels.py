#!/usr/bin/env python3
"""Read-only diagnostics (no network, no .env): are status events usable, how much repository
sharing is there, and how often do train and holdout rows share a repository?

Usage: python3 training/diagnose_labels.py [--data-dir data]
"""
import argparse, gzip, json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.features import parse_iso  # noqa: E402


def jsonl(path):
    if not path.exists():
        return
    op = gzip.open if path.suffix == ".gz" else open
    with op(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data-dir", type=Path, default=ROOT / "data")
    d = ap.parse_args().data_dir
    collected = datetime.fromisoformat(json.loads((d / "collection_meta.json").read_text())["collected_at"]).replace(tzinfo=timezone.utc)
    T = {"early": collected - timedelta(days=1095), "train": collected - timedelta(days=730), "test": collected - timedelta(days=365)}
    snaps = {}
    for r in jsonl(d / "maintenance_status_snapshots.jsonl"):
        snaps.setdefault(r["package"], []).append(parse_iso(r["observed_at"]))
    firsts = [min(v) for v in snaps.values()]
    print("status snapshots:", sum(len(v) for v in snaps.values()), "| packages:", len(snaps))
    if firsts:
        print("earliest snapshot:", min(firsts).date(), "| latest:", max(max(v) for v in snaps.values()).date())
    for s, t in T.items():
        usable = sum(1 for v in snaps.values() if min(v) <= t and max(v) > t)
        print(f"{s} T={t.date()}: packages with a snapshot on/before T AND one after T (needed for a dated transition): {usable}")
    repos = {r["package"]: (r.get("repository") or "").lower() for r in jsonl(d / "github_activity.jsonl.gz") if not r.get("error")}
    sizes = pd.Series([v for v in repos.values() if v]).value_counts()
    print("packages with GitHub record:", len(repos), "| distinct repositories:", len(sizes),
          "| packages in repositories shared by >=2:", int(sizes[sizes >= 2].sum()), "| largest repos:", sizes.head(5).to_dict())
    v2 = d / "v2"
    if (v2 / "dataset_test.csv").exists():
        o = {"keep_default_na": False, "na_values": [""]}
        tr = pd.concat([pd.read_csv(v2 / f"dataset_{n}.csv", **o) for n in ("train", "validation")])
        te = pd.read_csv(v2 / "dataset_test.csv", **o)
        seen = set(tr["repository"].fillna("")) - {""}
        print("holdout rows whose repository also appears in training/validation:", round(float(te["repository"].fillna("").isin(seen).mean()), 4))


if __name__ == "__main__":
    main()

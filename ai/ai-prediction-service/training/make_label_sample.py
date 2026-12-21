#!/usr/bin/env python3
"""Draw a stratified, blind sample of packages for HUMAN labelling (validity check of the v2 target).

Writes two files in reports/v2/human_labels/:
  label_sheet.csv : what the human sees (no model output, no automatic label) -> fill the 3 empty columns
  label_key.csv   : automatic labels (y_release_stop, y_class) -- do NOT open before labelling
One package per repository (siblings would otherwise count several times). Deterministic (seed 42).

Strata (default n=300, from the diagnostic holdout period): active at T x {stop, continue} (100 each),
inactive at T x {stop, continue} (50 each). Fewer rows are taken if a stratum is smaller.

Usage: python3 training/make_label_sample.py [--data-dir data/v2] [--out-dir reports/v2/human_labels] [--per-active 100 --per-inactive 50]
"""
import argparse
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data" / "v2")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "reports" / "v2" / "human_labels")
    ap.add_argument("--per-active", type=int, default=100)
    ap.add_argument("--per-inactive", type=int, default=50)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    if a.out_dir.exists() and any(a.out_dir.iterdir()):
        raise SystemExit(f"{a.out_dir} is not empty; refusing to overwrite labels already in progress.")
    df = pd.read_csv(a.data_dir / "dataset_test.csv", keep_default_na=False, na_values=[""])
    df["repository"] = df["repository"].fillna("").astype(str)
    df["_key"] = df["repository"].where(df["repository"] != "", "pkg:" + df["package"])
    df = df.sample(frac=1, random_state=a.seed).drop_duplicates("_key")   # one package per repository
    df["active"] = df["releases_12m"] >= 1
    parts = []
    for active, n in ((True, a.per_active), (False, a.per_inactive)):
        for stop in (1, 0):
            parts.append(df[(df["active"] == active) & (df["y_release_stop"] == stop)].head(n))
    s = pd.concat(parts).sample(frac=1, random_state=a.seed + 1).reset_index(drop=True)
    s.insert(0, "id", range(1, len(s) + 1))
    sheet = pd.DataFrame({
        "id": s["id"], "package": s["package"],
        "npm_url": "https://www.npmjs.com/package/" + s["package"],
        "github_url": s["repository"].map(lambda r: f"https://github.com/{r}" if r else ""),
        "window": "2025-11-27 .. 2026-11-27",
        "maintained_in_window (yes/no/unclear)": "",
        "finished_or_stable_not_abandoned (yes/no/unclear)": "",
        "notes": "",
    })
    key = s[["id", "package", "repository", "active", "releases_12m", "y_release_stop", "y_class"]]
    a.out_dir.mkdir(parents=True, exist_ok=True)
    sheet.to_csv(a.out_dir / "label_sheet.csv", index=False, encoding="utf-8-sig")
    key.to_csv(a.out_dir / "label_key.csv", index=False)
    (a.out_dir / "README.txt").write_text(
        "Label each package for the window above using npm release dates, GitHub commits/issues and any deprecation notice.\n"
        "maintained_in_window: yes = someone was visibly maintaining it (releases, fixes, issue handling); no = not; unclear.\n"
        "finished_or_stable_not_abandoned: yes = complete, stable library that needs no releases; no = abandoned or neglected.\n"
        "Do not open label_key.csv until every row is labelled. Use the same labeller(s) for all rows; "
        "have a second person label ~50 rows to measure agreement.\n", encoding="utf-8")
    print(f"{len(s)} packages sampled -> {a.out_dir}")
    print(s.groupby(["active", "y_release_stop"]).size().to_string())


if __name__ == "__main__":
    main()

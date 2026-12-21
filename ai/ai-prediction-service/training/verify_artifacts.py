#!/usr/bin/env python3
"""Fail loudly if v2 artifacts are inconsistent or stale. Usage: python3 training/verify_artifacts.py"""
import hashlib, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.features import FEATURE_PROFILES, LABEL_POLICY_VERSION, OUTCOME_COLUMNS  # noqa: E402


def main():
    errors = []
    info = json.loads((ROOT / "data/v2/dataset_info_v2.json").read_text())
    if info["label_policy_version"] != LABEL_POLICY_VERSION:
        errors.append("dataset policy version != code policy version")
    for name, digest in info["input_sha256"].items():
        p = ROOT / "data" / name
        if p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            errors.append(f"raw input changed since the build: {name}")
    metrics = json.loads((ROOT / "reports/v2/metrics_v2.json").read_text())
    if metrics["label_policy_version"] != LABEL_POLICY_VERSION:
        errors.append("metrics report policy version mismatch")
    for meta_path in sorted((ROOT / "models/v2").glob("metadata_*.json")):
        meta = json.loads(meta_path.read_text())
        if meta["label_policy_version"] != LABEL_POLICY_VERSION:
            errors.append(f"{meta_path.name}: policy version mismatch")
        if set(meta["features"]) & set(OUTCOME_COLUMNS):
            errors.append(f"{meta_path.name}: outcome column used as feature")
        if meta["features"] != FEATURE_PROFILES[meta["profile"]]:
            errors.append(f"{meta_path.name}: features differ from app.features profile")
        if meta["target"] == "release_stop" and not (meta.get("calibration") or {}).get("method"):
            errors.append(f"{meta_path.name}: binary model without calibration record")
        if "test_macro_f1" in meta:
            errors.append(f"{meta_path.name}: legacy 'test_macro_f1' key present")
        print(meta_path.name, meta["model_version"], "| validation", round(meta["validation_macro_f1"], 4),
              "| diagnostic holdout", round(meta["diagnostic_holdout_macro_f1"], 4))
    frozen = ROOT / "models/v2/FROZEN.json"
    if frozen.exists():
        fz = json.loads(frozen.read_text())
        tag = fz["model_tag"]
        for key, name in (("model", f"maintenance_{tag}.json"), ("metadata", f"metadata_{tag}.json")):
            if hashlib.sha256((ROOT / "models/v2" / name).read_bytes()).hexdigest() != fz["sha256"][key]:
                errors.append(f"FROZEN model changed after freezing: {name}")
        print("frozen:", fz["model_version"], "| first clean window T =", fz["first_clean_window"]["T"])
    if errors:
        print("\nFAILED:\n- " + "\n- ".join(errors)); sys.exit(1)
    print("\nOK: v2 artifacts consistent.")


if __name__ == "__main__":
    main()

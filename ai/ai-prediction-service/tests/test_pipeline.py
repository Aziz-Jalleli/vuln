import filecmp, json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
from app.features import (FEATURE_NAMES, FEATURE_PROFILES, OUTCOME_COLUMNS, compute_features,  # noqa: E402
                          label_outcome_v2, parse_iso)
from training.build_dataset_v2 import build_all  # noqa: E402
from synthetic import make_raw  # noqa: E402

S = datetime(2025, 1, 1, tzinfo=timezone.utc); E = datetime(2026, 1, 1, tzinfo=timezone.utc)
D = lambda s: parse_iso(s)


# ---------------- label policy
@pytest.mark.parametrize("releases,commits,cls,stop", [
    ([("1.0.0", D("2025-06-01T00:00:00Z"))], None, "continuing", 0),
    ([("1.0.0", D("2025-06-01T00:00:00Z"))], 0, "continuing", 0),
    ([("1.1.0-beta.1", D("2025-06-01T00:00:00Z"))], 0, "stalled", 1),   # prerelease only
    ([], 5, "stalled", 1),
    ([], 0, "dormant", 1),
    ([], None, None, 1),                                                 # unknown class, binary known
    ([("1.0.0", D("2024-12-31T23:59:59Z"))], 0, "dormant", 1),           # before window
    ([("1.0.0", D("2026-01-01T00:00:00Z"))], 0, "continuing", 0),        # end inclusive
    ([("1.0.0", D("2025-01-01T00:00:00Z"))], 0, "dormant", 1),           # start exclusive
])
def test_label_cases(releases, commits, cls, stop):
    out = label_outcome_v2(releases, S, E, future_commits=commits)
    assert out["y_class"] == cls and out["y_release_stop"] == stop


def test_policy_is_monotone_in_activity():
    base = label_outcome_v2([], S, E, 0)["y_class"]
    more = label_outcome_v2([], S, E, 100)["y_class"]
    best = label_outcome_v2([("1.0.0", D("2025-02-01T00:00:00Z"))], S, E, 0)["y_class"]
    order = ["dormant", "stalled", "continuing"]
    assert order.index(base) <= order.index(more) <= order.index(best)


def test_no_outcome_in_features_and_profiles_nested():
    assert not set(OUTCOME_COLUMNS) & set(FEATURE_NAMES)
    assert set(FEATURE_PROFILES["release_only"]) < set(FEATURE_PROFILES["github_basic"]) < set(FEATURE_PROFILES["full"])


def test_features_ignore_future_releases():
    rel = [("1.0.0", D("2024-01-01T00:00:00Z")), ("1.1.0", D("2024-06-01T00:00:00Z")),
           ("2.0.0", D("2025-06-01T00:00:00Z"))]
    T = D("2025-01-01T00:00:00Z")
    a = compute_features(rel, T); b = compute_features(rel[:2], T)
    assert a.keys() == b.keys() and all((a[k] == b[k]) or (a[k] != a[k] and b[k] != b[k]) for k in a)


# ---------------- dataset build
@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("raw")
    hist = make_raw(base / "data")
    info = build_all(base / "data", base / "out1")
    return base, hist, info


def test_build_outputs_and_shapes(built):
    base, hist, info = built
    assert info["label_policy_version"] == "v2-release-continuation"
    for f in ("dataset_train.csv", "dataset_validation.csv", "dataset_test.csv", "dataset_info_v2.json"):
        assert (base / "out1" / f).exists()
    te = pd.read_csv(base / "out1" / "dataset_test.csv", keep_default_na=False, na_values=[""])
    assert "nan" in set(te["package"].astype(str))                      # package named "nan" preserved
    from app.features import EXTRA_RELEASE_FEATURES
    assert list(te.columns) == ["package", "repository", "snapshot", *FEATURE_NAMES, *EXTRA_RELEASE_FEATURES, *OUTCOME_COLUMNS]
    assert not te.duplicated(["package", "snapshot"]).any()
    assert info["splits"]["test"]["y_class_null"] > 0                    # packages without GitHub kept
    assert te["y_release_stop"].notna().all()


def test_binary_label_matches_recomputation(built):
    base, hist, _ = built
    te = pd.read_csv(base / "out1" / "dataset_test.csv", keep_default_na=False, na_values=[""]).set_index("package")
    rels = {r["name"]: r["releases"] for r in hist if "releases" in r}
    start, end = datetime(2025, 11, 27, tzinfo=timezone.utc), datetime(2026, 11, 27, tzinfo=timezone.utc)
    for name in list(te.index)[:200]:
        stable = [v for v, d in rels[name] if start < parse_iso(d) <= end and "-" not in v]
        assert te.loc[name, "y_release_stop"] == int(len(stable) == 0)


def test_build_deterministic_and_refuses_overwrite(built):
    base, _, _ = built
    build_all(base / "data", base / "out2")
    for f in ("dataset_train.csv", "dataset_validation.csv", "dataset_test.csv", "dataset_info_v2.json"):
        assert filecmp.cmp(base / "out1" / f, base / "out2" / f, shallow=False), f
    with pytest.raises(SystemExit):
        build_all(base / "data", base / "out1")
    build_all(base / "data", base / "out1", force=True)


# ---------------- training smoke test
def test_training_smoke(built, tmp_path):
    base, _, _ = built
    out = subprocess.run([sys.executable, str(ROOT / "training" / "train_v2.py"), "--data-dir", str(base / "out1"),
                          "--models-dir", str(tmp_path / "m"), "--reports-dir", str(tmp_path / "r"),
                          "--bootstrap", "20"], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-2000:]
    meta = json.loads((tmp_path / "m" / "metadata_release_stop_release_only.json").read_text())
    assert "test_macro_f1" not in meta and meta["evaluation_status"].startswith("diagnostic")
    assert set(meta["features"]) == set(FEATURE_PROFILES["release_only"])
    metrics = json.loads((tmp_path / "r" / "metrics_v2.json").read_text())
    for run in metrics["runs"].values():
        assert run["validation"]["role"].startswith("model selection")
        assert run["diagnostic_holdout"]["role"].startswith("DIAGNOSTIC")
    assert (tmp_path / "r" / "EVALUATION_V2.md").exists()

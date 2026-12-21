import json, subprocess, sys
from pathlib import Path

import numpy as np, pandas as pd, pytest, xgboost as xgb
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
from app.calibration import apply_calibration  # noqa: E402
from app.features import FEATURE_PROFILES  # noqa: E402
from training.build_dataset_v2 import build_all  # noqa: E402
from synthetic import make_raw  # noqa: E402


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    base = tmp_path_factory.mktemp("v2api")
    make_raw(base / "data"); build_all(base / "data", base / "v2")
    r = subprocess.run([sys.executable, str(ROOT / "training" / "train_v2.py"), "--data-dir", str(base / "v2"),
                        "--models-dir", str(base / "models"), "--reports-dir", str(base / "rep"), "--bootstrap", "5"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
    return base


@pytest.fixture()
def client(setup, monkeypatch):
    from app import router_v2
    router_v2._cache.clear()
    monkeypatch.setenv("MODEL_V2_DIR", str(setup / "models"))
    app = FastAPI(); app.include_router(router_v2.router); app.include_router(router_v2.legacy_router)
    return TestClient(app)


def body(rel, **kw):
    return {"package": "x", "releases": [{"version": v, "published_at": d} for v, d in rel], "as_of": "2026-06-01T00:00:00Z", **kw}


ACTIVE = [(f"1.{i}.0", f"2026-{1 + i // 10:02d}-{1 + i % 27:02d}T00:00:00Z") for i in range(12)] + [("0.9.0", "2024-01-01T00:00:00Z")]
OLD = [("1.0.0", "2019-01-01T00:00:00Z"), ("1.1.0", "2019-06-01T00:00:00Z"), ("1.2.0", "2020-01-01T00:00:00Z")]


def test_response_contract(client):
    j = client.post("/v2/release-stop", json=body(ACTIVE)).json()
    assert 0 <= j["probability_no_stable_release_12m"] <= 1 and j["active_at_as_of"] is True
    assert j["evaluation_status"].startswith("diagnostic") and j["label_policy_version"] == "v2-release-continuation"
    assert len(j["top_factors"]) == 3 and any("not an unsafe package" in w for w in j["warnings"])


def test_prerelease_stream_is_flagged(client):
    pre = [(f"2.0.0-nightly.{i}", f"2026-{1 + i // 10:02d}-{1 + i % 27:02d}T00:00:00Z") for i in range(12)] + [("1.0.0", "2024-01-01T00:00:00Z")]
    j = client.post("/v2/release-stop", json=body(pre)).json()
    assert any("prereleases" in w for w in j["warnings"])
    assert not any("prereleases" in w for w in client.post("/v2/release-stop", json=body(ACTIVE)).json()["warnings"])


def test_inactive_package_is_flagged_and_more_likely_to_stop(client):
    a = client.post("/v2/release-stop", json=body(ACTIVE)).json()
    o = client.post("/v2/release-stop", json=body(OLD)).json()
    assert o["active_at_as_of"] is False and any("adds little" in w for w in o["warnings"])
    assert o["raw_model_probability"] > a["raw_model_probability"]


def test_train_serve_parity(setup, client):
    meta = __import__("json").loads((setup / "models" / "metadata_release_stop_release_only.json").read_text())
    booster = xgb.Booster(); booster.load_model(str(setup / "models" / "maintenance_release_stop_release_only.json"))
    from app.features import compute_features, parse_iso
    import gzip, json
    te = pd.read_csv(setup / "v2" / "dataset_test.csv", keep_default_na=False, na_values=[""]).set_index("package")
    checked = 0
    with gzip.open(setup / "data" / "npm_release_history.jsonl.gz", "rt") as f:
        for line in f:
            row = json.loads(line)
            if "error" in row or row["name"] not in te.index:
                continue
            rel = [(v, d) for v, d in row["releases"] if parse_iso(d) <= parse_iso("2025-11-27T00:00:00Z")]
            r = client.post("/v2/release-stop", json={"package": row["name"], "as_of": "2025-11-27T00:00:00Z",
                            "releases": [{"version": v, "published_at": d} for v, d in row["releases"]]})
            assert r.status_code == 200
            x = te.loc[row["name"], meta["features"]].to_numpy(dtype=float).reshape(1, -1)
            p = float(booster.predict(xgb.DMatrix(x, feature_names=meta["features"]))[0])
            assert abs(r.json()["raw_model_probability"] - p) < 1e-4
            checked += 1
            if checked == 20: break
    assert checked == 20


@pytest.mark.parametrize("payload", [
    {"package": "x", "ecosystem": "PyPI", "releases": [{"version": "1.0.0", "published_at": "2024-01-01T00:00:00Z"}]},
    {"package": "x", "releases": []},
    {"package": "x", "releases": [{"version": "1.0.0", "published_at": "not a date"}]}])
def test_invalid_inputs_422(client, payload):
    assert client.post("/v2/release-stop", json=payload).status_code == 422


def test_no_release_before_as_of_422(client):
    assert client.post("/v2/release-stop", json=body([("1.0.0", "2027-01-01T00:00:00Z")])).status_code == 422


def test_missing_model_is_503(monkeypatch, tmp_path):
    from app import router_v2
    router_v2._cache.clear(); monkeypatch.setenv("MODEL_V2_DIR", str(tmp_path))
    app = FastAPI(); app.include_router(router_v2.router); app.include_router(router_v2.legacy_router)
    assert TestClient(app).post("/v2/release-stop", json=body(ACTIVE)).status_code == 503


def test_calibration_functions_monotone_and_bounded():
    p = np.linspace(0.001, 0.999, 50)
    for cal in ({"method": "platt", "coef": 1.2, "intercept": -0.3},
                {"method": "isotonic", "x": [0.0, 0.5, 1.0], "y": [0.0, 0.4, 1.0]}, {"method": "raw"}, None):
        out = apply_calibration(cal, p)
        assert (out >= 0).all() and (out <= 1).all() and (np.diff(out) >= -1e-12).all()


def test_batch_returns_per_item_results_and_errors(client):
    items = [body(ACTIVE), body([("1.0.0", "2027-01-01T00:00:00Z")]), body(OLD)]
    j = client.post("/v2/release-stop/batch", json={"items": items}).json()
    assert [r["index"] for r in j["results"]] == [0, 1, 2] and j["failed"] == 1
    assert j["results"][0]["result"] is not None and j["results"][1]["result"] is None
    assert "no release published" in j["results"][1]["error"]
    single = client.post("/v2/release-stop", json=items[2]).json()
    assert j["results"][2]["result"] == single           # batch == single, same code path


def test_batch_limits_and_missing_model(client, monkeypatch, tmp_path):
    assert client.post("/v2/release-stop/batch", json={"items": []}).status_code == 422
    assert client.post("/v2/release-stop/batch", json={"items": [body(ACTIVE)] * 501}).status_code == 422
    from app import router_v2
    router_v2._cache.clear(); monkeypatch.setenv("MODEL_V2_DIR", str(tmp_path))
    assert client.post("/v2/release-stop/batch", json={"items": [body(ACTIVE)]}).status_code == 503


def test_freeze_and_frozen_evaluation(setup, tmp_path):
    import shutil, json
    models = tmp_path / "models"; shutil.copytree(setup / "models", models)
    run = lambda *args: subprocess.run([sys.executable, *args], capture_output=True, text=True)
    r = run(str(ROOT / "training" / "freeze_v2.py"), "--models-dir", str(models), "--data-dir", str(setup / "v2"))
    assert r.returncode == 0, r.stderr[-1500:]
    assert run(str(ROOT / "training" / "freeze_v2.py"), "--models-dir", str(models), "--data-dir", str(setup / "v2")).returncode != 0
    fz = json.loads((models / "FROZEN.json").read_text())
    assert fz["first_clean_window"]["T"] == "2026-11-27" and "forbidden_before_reporting" in fz["protocol"]
    args = [str(ROOT / "training" / "evaluate_frozen.py"), "--data-dir", str(setup / "v2"), "--models-dir", str(models),
            "--out-dir", str(tmp_path / "rep"), "--bootstrap", "10"]
    wrong = run(*args)                                    # synthetic holdout T=2025-11-27 != pre-registered T
    assert wrong.returncode != 0 and "pre-registered" in (wrong.stderr + wrong.stdout)
    ok = run(*args, "--expected-T", "2025-11-27")
    assert ok.returncode == 0, ok.stderr[-1500:]
    rep = json.loads((tmp_path / "rep" / "frozen_evaluation_T2025-11-27.json").read_text())
    assert "met" in rep["primary_criterion"] and rep["cohorts"]["active_at_T"]["rows"] > 0
    with open(models / "maintenance_release_stop_release_only.json", "ab") as f:      # tampering is detected
        f.write(b" ")
    assert run(*args, "--expected-T", "2025-11-27").returncode != 0


def test_main_and_legacy_paths_agree(client):
    a = client.post("/v2/release-stop", json=body(ACTIVE)).json()
    b = client.post("/v2/experimental/release-stop", json=body(ACTIVE)).json()
    assert a == b


# ------------------------------------------------------------------ v1-parity endpoints under /v2
def test_model_info_and_evaluation(client, setup, monkeypatch):
    monkeypatch.setenv("V2_REPORTS_DIR", str(setup / "rep"))
    j = client.get("/v2/model-info").json()
    assert j["label_policy_version"] == "v2-release-continuation" and j["frozen"] is None and j["limitations"]
    ev = client.get("/v2/model-evaluation").json()
    assert ev["metrics"] and ev["evaluation_status"].startswith("diagnostic")
    monkeypatch.setenv("V2_REPORTS_DIR", str(setup / "nowhere"))
    assert client.get("/v2/model-evaluation").status_code == 404
    assert client.get("/v2/experimental/model-info").status_code == 404      # alias only carries the prediction routes


def test_maintenance_risk_aliases(client):
    a = client.post("/v2/maintenance-risk", json=body(ACTIVE)).json()
    assert a == client.post("/v2/release-stop", json=body(ACTIVE)).json()
    r = client.post("/v2/maintenance-risk/batch", json={"items": [body(ACTIVE), body([("1.0.0", "2030-01-01T00:00:00Z")])]}).json()
    assert r["failed"] == 1 and r["results"][0]["result"]["package"] == "x"


def test_risk_score_maps_probability(client, monkeypatch):
    import types
    from app.schemas import RiskScoreResponse
    seen = {}
    def fake(req):
        seen["level"] = req.maintenance_risk
        return RiskScoreResponse(vulnerability_id=req.vulnerability_id, score=50, priority="medium", breakdown={}, weights_version="t")
    monkeypatch.setitem(sys.modules, "app.scoring", types.SimpleNamespace(risk_score=fake))
    base = {"vulnerability_id": "X", "cvss": 7.5}
    j = client.post("/v2/risk-score", json={**base, "maintenance_stop_probability": 0.8}).json()
    assert seen["level"] == "high" and j["maintenance_level_used"] == "high" and j["warnings"]
    client.post("/v2/risk-score", json={**base, "maintenance_stop_probability": 0.1}); assert seen["level"] == "low"
    j = client.post("/v2/risk-score", json={**base, "maintenance_stop_probability": 0.8, "maintenance_risk": "low"}).json()
    assert seen["level"] == "low" and j["warnings"] == []
    assert client.post("/v2/risk-score", json={**base, "maintenance_stop_probability": 1.5}).status_code == 422


def test_package_context_degrades_gracefully(client, monkeypatch):
    import httpx
    class Boom:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): raise httpx.ConnectError("offline")
        async def __aexit__(self, *a): return False
    monkeypatch.setattr("app.router_v2.httpx.AsyncClient", Boom)
    j = client.post("/v2/package-context", json={"package": "lodash", "version": "4.17.21"}).json()
    assert j["deps_dev"] is None and j["warnings"]


def test_v2_training_guards_and_success(client, setup, tmp_path, monkeypatch):
    import shutil, time
    from app import router_v2
    models = tmp_path / "models"; shutil.copytree(setup / "models", models)
    monkeypatch.setenv("MODEL_V2_DIR", str(models)); monkeypatch.setenv("V2_DATA_DIR", str(setup / "v2"))
    monkeypatch.setenv("V2_REPORTS_DIR", str(tmp_path / "rep")); monkeypatch.setenv("V2_TRAIN_BOOTSTRAP", "5")
    for k in ("TRAINING_API_KEY", "ENABLE_V2_TRAINING"):
        monkeypatch.delenv(k, raising=False)
    assert client.post("/v2/train").status_code == 503                                  # no key configured
    monkeypatch.setenv("TRAINING_API_KEY", "secret")
    assert client.post("/v2/train", headers={"X-Training-Key": "wrong"}).status_code == 401
    assert client.post("/v2/train", headers={"X-Training-Key": "secret"}).status_code == 503   # not enabled
    monkeypatch.setenv("ENABLE_V2_TRAINING", "true")
    (models / "FROZEN.json").write_text("{\"frozen_at\": \"x\", \"first_clean_window\": {}}")
    assert client.post("/v2/train", headers={"X-Training-Key": "secret"}).status_code == 409   # frozen
    (models / "FROZEN.json").unlink()
    r = client.post("/v2/train", headers={"X-Training-Key": "secret"})
    assert r.status_code == 202
    for _ in range(240):
        st = client.get("/v2/train/status").json()
        if st["status"] != "running":
            break
        time.sleep(1)
    assert st["status"] == "completed", st
    assert (tmp_path / "rep" / "metrics_v2.json").is_file()
    assert client.post("/v2/maintenance-risk", json=body(ACTIVE)).status_code == 200


def test_v1_compat_shape_and_levels(client):
    from app import router_v2
    from app.schemas import MaintenanceRiskRequest
    mk = lambda rel, **kw: MaintenanceRiskRequest(package="x", as_of="2026-06-01T00:00:00Z", releases=[
        {"version": v, "published_at": d} for v, d in rel], **kw)
    for rel in (ACTIVE, OLD):
        r = router_v2.predict_v1_compat(mk(rel))
        p = client.post("/v2/maintenance-risk", json=body(rel)).json()["probability_no_stable_release_12m"]
        assert r.level == router_v2.level_from_probability(p) and abs(r.probabilities["high"] - p) < 1e-3
        assert abs(sum(r.probabilities.values()) - 1) < 1e-3 and not r.deprecated_override
        assert r.model_version == client.get("/v2/model-info").json()["model_version"] and len(r.top_factors) == 3
        assert not any("Uses release history only" in w for w in r.warnings)   # no per-package boilerplate
    d = router_v2.predict_v1_compat(mk(ACTIVE, deprecated=True))
    assert d.level == "high" and d.deprecated_override
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        router_v2.predict_v1_compat(mk([("1.0.0", "2030-01-01T00:00:00Z")]))
    assert e.value.status_code == 422


# ------------------------------------------------------------------ Maven
def test_maven_prerelease_detection():
    from app.features import is_prerelease
    pre = ["1.0.0-RC1", "5.0.0-M1", "2.0.0.CR2", "1.0.0-alpha-2", "3.0-beta", "1.0.0.Beta1", "2.1-SNAPSHOT", "1.0rc1",
           "4.0.0-b01", "2.0.0-incubating", "1.0.0.M3", "1.0.0-preview.2"]
    stable = ["1.0.0", "33.0.0-jre", "33.0.0-android", "5.3.1.Final", "2.0.0.RELEASE", "1.2.3.GA", "4.1.0-sp1", "1.0.0.v20200101", "2.2"]
    assert all(is_prerelease(v, "Maven") for v in pre), [v for v in pre if not is_prerelease(v, "Maven")]
    assert not any(is_prerelease(v, "Maven") for v in stable), [v for v in stable if is_prerelease(v, "Maven")]
    assert is_prerelease("1.0.0-beta.1", "npm") and not is_prerelease("33.0.0-jre".split("-")[0], "npm")
    assert is_prerelease("33.0.0-jre", "npm")            # npm keeps the semver rule (unchanged behaviour)


@pytest.fixture(scope="module")
def maven_setup(tmp_path_factory):
    from synthetic import make_raw_maven
    base = tmp_path_factory.mktemp("v2maven")
    make_raw_maven(base / "data")
    info = build_all(base / "data", base / "v2_maven", ecosystem="maven")
    r = subprocess.run([sys.executable, str(ROOT / "training" / "train_v2.py"), "--data-dir", str(base / "v2_maven"),
                        "--models-dir", str(base / "models"), "--reports-dir", str(base / "rep"), "--bootstrap", "5"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
    return base, info


def test_maven_dataset_and_training(maven_setup):
    base, info = maven_setup
    assert info["ecosystem"] == "maven" and "maven_release_history.jsonl.gz" in info["input_sha256"]
    df = pd.read_csv(base / "v2_maven" / "dataset_train.csv", keep_default_na=False, na_values=[""])
    assert len(df) > 100 and df["package"].str.contains(":").all() and set(df["y_release_stop"]) == {0, 1}
    assert (df["repository"].fillna("") == "").any()                    # artifacts without a repository are kept
    meta = json.loads((base / "models" / "metadata_release_stop_release_only.json").read_text())
    assert meta["ecosystem"] == "maven" and meta["model_version"].startswith("xgb-maven-")


def test_maven_group_clusters_use_group_id(maven_setup):
    import json as _j
    sys.path.insert(0, str(ROOT / "training"))
    from train_v2 import clusters
    df = pd.read_csv(maven_setup[0] / "v2_maven" / "dataset_train.csv", keep_default_na=False, na_values=[""])
    df["repository"] = ""                                                # no repository known at all
    groups = clusters(df)
    assert max(len(g) for g in groups) >= 3 and len(groups) < len(df)   # siblings of one groupId share a cluster


def test_maven_endpoints(maven_setup, setup, monkeypatch):
    from app import router_v2
    base, _ = maven_setup
    router_v2._cache.clear()
    monkeypatch.setenv("MODEL_V2_DIR", str(setup / "models")); monkeypatch.setenv("MODEL_V2_MAVEN_DIR", str(base / "models"))
    monkeypatch.setenv("V2_REPORTS_MAVEN_DIR", str(base / "rep"))
    app = FastAPI(); app.include_router(router_v2.router)
    c = TestClient(app)
    mv = {**body(ACTIVE), "ecosystem": "Maven", "package": "org.g:art"}
    j = c.post("/v2/release-stop", json=mv).json()
    assert j["ecosystem"] == "Maven" and j["model_version"].startswith("xgb-maven-") and router_v2.MAVEN_NOTE in j["warnings"]
    n = c.post("/v2/release-stop", json=body(ACTIVE)).json()
    assert n["model_version"].startswith("xgb-npm-") and router_v2.MAVEN_NOTE not in n["warnings"]
    assert c.get("/v2/model-info?ecosystem=Maven").json()["ecosystem"] == "Maven"
    assert c.get("/v2/model-evaluation?ecosystem=Maven").json()["metrics"]
    b = c.post("/v2/release-stop/batch", json={"items": [mv, body(ACTIVE)]}).json()
    assert b["failed"] == 0
    from app.schemas import MaintenanceRiskRequest
    r = router_v2.predict_v1_compat(MaintenanceRiskRequest(**{**mv, "releases": mv["releases"]}))
    assert r.ecosystem == "Maven" and router_v2.MAVEN_NOTE not in r.warnings
    router_v2._cache.clear()
    monkeypatch.setenv("MODEL_V2_MAVEN_DIR", str(base / "nowhere"))
    assert c.post("/v2/release-stop", json=mv).status_code == 503        # Maven model missing -> 503, npm unaffected
    assert c.post("/v2/release-stop", json=body(ACTIVE)).status_code == 200


# ------------------------------------------------------------------ robustness: edge cases and reliability
def test_duplicate_versions_counted_once(client):
    base = [("1.0.0", "2026-01-01T00:00:00Z"), ("1.1.0", "2026-03-01T00:00:00Z"), ("1.2.0", "2026-04-01T00:00:00Z")]
    a = client.post("/v2/release-stop", json=body(base)).json()
    b = client.post("/v2/release-stop", json=body(base + [("1.1.0", "2026-03-01T00:00:00Z"), ("1.0.0", "2026-02-01T00:00:00Z")])).json()
    assert a["raw_model_probability"] == b["raw_model_probability"]
    assert any("duplicate" in w for w in b["warnings"]) and not any("duplicate" in w for w in a["warnings"])


def test_input_order_does_not_matter(client):
    rel = [("1.0.0", "2026-01-01T00:00:00Z"), ("1.1.0", "2026-03-01T00:00:00Z"), ("1.2.0", "2026-05-01T00:00:00Z")]
    a = client.post("/v2/release-stop", json=body(rel)).json()
    b = client.post("/v2/release-stop", json=body(list(reversed(rel)))).json()
    assert a["raw_model_probability"] == b["raw_model_probability"]


@pytest.mark.parametrize("rel", [
    [("1.0.0", "2026-03-01T00:00:00Z")],                                              # single release
    [("1.0.0-beta.1", "2026-03-01T00:00:00Z"), ("1.0.0-beta.2", "2026-05-01T00:00:00Z")],  # never stable
    [("1.0.0", "2026-03-01T00:00:00Z"), ("1.0.1", "2026-03-01T00:00:00Z")],            # same day
    [("1.0.0", "2012-01-01T00:00:00Z"), ("1.1.0", "2013-01-01T00:00:00Z")],            # very old
    [("latest", "2026-01-01T00:00:00Z"), ("v1", "2026-03-01T00:00:00Z")],              # odd version strings
    [("1.0.0", "2026-01-01T00:00:00"), ("1.1.0", "2026-03-01T00:00:00")],              # naive timestamps
])
def test_odd_histories_return_a_valid_probability(client, rel):
    r = client.post("/v2/release-stop", json=body(rel))
    assert r.status_code == 200
    j = r.json()
    assert 0.0 <= j["probability_no_stable_release_12m"] <= 1.0
    assert j["reliability"] in {"high", "medium", "low"}


def test_never_stable_package_is_flagged_low_reliability(client):
    j = client.post("/v2/release-stop", json=body([("1.0.0-beta.1", "2026-03-01T00:00:00Z"), ("1.0.0-beta.2", "2026-05-01T00:00:00Z"),
                                                   ("1.0.0-beta.3", "2026-05-20T00:00:00Z")])).json()
    assert j["reliability"] == "low" and any("no stable release" in r for r in j["reliability_reasons"])
    assert any("No stable" in w for w in j["warnings"])


def test_reliability_levels():
    from app.router_v2 import assess_reliability
    nan = float("nan")
    ok = dict(releases_12m=4, days_since_last_stable_release=30.0, prerelease_share_12m=0.0, age_days=2000.0)
    assert assess_reliability(ok, 12, 0.10, 0.51) == ("high", [])
    lvl, why = assess_reliability(ok, 12, 0.45, 0.51)            # near the threshold
    assert lvl == "medium" and "threshold" in why[0]
    assert assess_reliability(ok, 4, 0.10, 0.51)[0] == "medium"  # short history
    assert assess_reliability({**ok, "age_days": 200.0}, 12, 0.10, 0.51)[0] == "medium"
    assert assess_reliability(ok, 2, 0.10, 0.51)[0] == "low"
    assert assess_reliability({**ok, "releases_12m": 0}, 12, 0.10, 0.51)[0] == "low"
    assert assess_reliability({**ok, "days_since_last_stable_release": nan}, 12, 0.10, 0.51)[0] == "low"
    assert assess_reliability({**ok, "prerelease_share_12m": 1.0}, 12, 0.10, 0.51)[0] == "low"


def test_demo_strict_validation_still_passes(client):
    from app.router_v2 import ReleaseStopResponse
    j = client.post("/v2/release-stop", json=body(ACTIVE)).json()
    ReleaseStopResponse.model_validate(j, strict=True)


def test_maven_freeze_and_frozen_evaluation(maven_setup, setup, tmp_path):
    import shutil
    base, _ = maven_setup
    models = tmp_path / "models"; shutil.copytree(base / "models", models)
    run = lambda *args: subprocess.run([sys.executable, *args], capture_output=True, text=True)
    freeze = [str(ROOT / "training" / "freeze_v2.py"), "--models-dir", str(models), "--data-dir", str(base / "v2_maven")]
    assert run(*freeze).returncode != 0                                    # default ecosystem is npm: refuses a Maven model
    r = run(*freeze, "--ecosystem", "maven")
    assert r.returncode == 0, r.stderr[-1500:]
    fz = json.loads((models / "FROZEN.json").read_text())
    assert fz["ecosystem"] == "maven" and fz["model_version"].startswith("xgb-maven-")
    ev = [str(ROOT / "training" / "evaluate_frozen.py"), "--data-dir", str(base / "v2_maven"), "--models-dir", str(models),
          "--out-dir", str(tmp_path / "rep"), "--bootstrap", "10", "--expected-T", fz["first_clean_window"]["T"]]
    assert run(*ev).returncode != 0                                        # npm default vs Maven freeze: refused
    wrong_T = run(*ev[:-1], "2000-01-01", "--ecosystem", "maven")
    assert wrong_T.returncode != 0 and "pre-registered" in (wrong_T.stderr + wrong_T.stdout)
    real_T = json.loads((base / "v2_maven" / "dataset_info_v2.json").read_text())["periods"]["test"]["T"]
    ok = run(*ev[:-1], real_T, "--ecosystem", "maven")
    assert ok.returncode == 0, ok.stderr[-1500:]
    rep = json.loads((tmp_path / "rep" / f"frozen_evaluation_T{real_T}.json").read_text())
    assert rep["ecosystem"] == "maven" and "met" in rep["primary_criterion"]
    # the npm freeze flow must not accept this Maven dataset either
    assert run(str(ROOT / "training" / "evaluate_frozen.py"), "--data-dir", str(base / "v2_maven"), "--models-dir", str(models),
               "--out-dir", str(tmp_path / "rep2"), "--ecosystem", "npm", "--expected-T", real_T).returncode != 0


# ------------------------------------------------------------------ v2.1: richer features, confidence, profile choice
def test_extra_features_values_and_no_future_leak():
    from datetime import datetime, timezone
    from app.features import EXTRA_RELEASE_FEATURES, compute_extra_features
    d = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)  # noqa: E731
    rel = [("1.0.0", d("2022-01-10")), ("1.1.0", d("2022-06-05")), ("1.2.0", d("2023-02-14")), ("1.3.0", d("2023-09-20")),
           ("1.4.0-beta.1", d("2024-03-01")), ("1.4.0", d("2024-05-12")), ("1.5.0", d("2024-09-30")), ("2.0.0-rc.1", d("2025-02-02"))]
    T = d("2024-11-27")
    f = compute_extra_features(rel, T)
    assert list(f) == EXTRA_RELEASE_FEATURES
    assert f["releases_3m"] == 1 and f["stable_releases_12m"] == 2          # 1.4.0 (May) and 1.5.0 (Sep); the beta is not stable
    assert f["last_gap_days"] == 141 and f["max_gap_days"] == 254
    assert f["overdue_ratio"] == pytest.approx(58 / 154.5)                  # 58 days since stable / median gap of 154.5
    assert compute_extra_features(rel + [("9.9.9", d("2030-01-01"))], T) == f   # releases after T are ignored
    one = compute_extra_features([("1.0.0", d("2024-01-01"))], T)
    assert one["overdue_ratio"] != one["overdue_ratio"] and one["last_gap_days"] != one["last_gap_days"]   # NaN, never inf
    same_day = compute_extra_features([("1.0.0", d("2024-01-01")), ("1.0.1", d("2024-01-01"))], T)
    assert same_day["overdue_ratio"] != same_day["overdue_ratio"]           # zero median gap -> NaN, not infinity


def test_conformal_sets_cover_and_are_monotone():
    from app.confidence import check_coverage, decision_confidence, fit_conformal, prediction_set
    rng = np.random.default_rng(0)
    p = rng.uniform(0.01, 0.99, 4000)
    y = (rng.uniform(size=4000) < p).astype(int)            # perfectly calibrated synthetic probabilities
    act = rng.uniform(size=4000) < 0.6
    cal_idx, te_idx = np.arange(2000), np.arange(2000, 4000)
    conf = fit_conformal(y[cal_idx], p[cal_idx], act[cal_idx], alpha=0.10)
    chk = check_coverage(conf, y[te_idx], p[te_idx], act[te_idx])
    assert 0.86 <= chk["all"]["coverage"] <= 0.94            # ~90% target on exchangeable data
    assert prediction_set(conf, 0.99, True) == ["stop"] and decision_confidence(["stop"]) == "confident"
    assert decision_confidence(["continue", "stop"]) == "uncertain" and decision_confidence([]) == "uncertain"
    assert set(prediction_set(conf, 0.5, True)) == {"continue", "stop"}   # a coin flip cannot be called at 90%
    assert chk["all"]["accuracy_when_confident"] > 0.8


def test_response_has_confidence_fields(client):
    j = client.post("/v2/release-stop", json=body(ACTIVE)).json()
    assert j["decision_confidence"] in {"confident", "uncertain"} and j["prediction_set"]
    assert j["confidence_detail"]["target_coverage"] == pytest.approx(0.9)
    assert (len(j["prediction_set"]) == 1) == (j["decision_confidence"] == "confident")


def test_training_writes_confidence_ranking_and_plus_profile(setup):
    meta = json.loads((setup / "models" / "metadata_release_stop_release_only.json").read_text())
    assert meta["confidence"]["holdout_check"]["all"]["rows"] > 0
    plus = json.loads((setup / "models" / "metadata_release_stop_release_plus.json").read_text())
    assert "overdue_ratio" in plus["features"] and plus["features"][:13] == meta["features"]
    rep = json.loads((setup / "rep" / "metrics_v2.json").read_text())
    rk = rep["runs"]["release_stop_release_only"]["diagnostic_holdout_ranking"]["all"]
    assert set(rk["top"]) == {"5%", "10%", "20%"} and rk["base_stop_rate"] > 0


def test_serve_release_plus_profile(setup, monkeypatch):
    from app import router_v2
    router_v2._cache.clear()
    monkeypatch.setenv("MODEL_V2_DIR", str(setup / "models")); monkeypatch.setenv("V2_SERVING_PROFILE", "release_plus")
    app = FastAPI(); app.include_router(router_v2.router)
    j = TestClient(app).post("/v2/release-stop", json=body(ACTIVE)).json()
    assert j["model_version"].endswith("release_stop_release_plus") and 0 <= j["probability_no_stable_release_12m"] <= 1
    monkeypatch.setenv("V2_SERVING_PROFILE", "nonsense")
    assert TestClient(app).post("/v2/release-stop", json=body(ACTIVE)).status_code == 503


def test_compare_profiles_rule():
    sys.path.insert(0, str(ROOT / "training"))
    from compare_profiles import BASE, NEW, decide
    mk = lambda ll, f1: {"validation": {"models": {"model": {"log_loss": ll, "macro_f1": f1}}},  # noqa: E731
                         "diagnostic_holdout": {"models": {"model": {"log_loss": ll, "macro_f1": f1}}}}
    assert decide({BASE: mk(0.50, 0.84), NEW: mk(0.49, 0.84)})["decision"].startswith("adopt")
    assert decide({BASE: mk(0.50, 0.84), NEW: mk(0.499, 0.84)})["decision"] == "keep release_only"   # gain below the bar
    assert decide({BASE: mk(0.50, 0.84), NEW: mk(0.48, 0.82)})["decision"] == "keep release_only"    # F1 drop too large
    assert decide({BASE: mk(0.5, 0.8)})["decision"] == "undecided"

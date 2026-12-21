"""EXPERIMENTAL v2 endpoint: probability that a package publishes NO stable release in the next 12 months.

Additive: the v1 endpoints are untouched. Serves the release-only profile (exactly the inputs a scan has).
It measures observed release activity, NOT safety or vulnerability. Evaluated so far only on a diagnostic
holdout (see reports/v2/EVALUATION_V2.md); no human-label validation yet.
"""
from __future__ import annotations

import json
import math
import os
import secrets
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

import numpy as np
import xgboost as xgb
import httpx
from urllib.parse import quote
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, Field

from .calibration import apply_calibration
from .confidence import decision_confidence, prediction_set
from .features import (FEATURE_LABELS, LABEL_POLICY_V2_TEXT, compute_extra_features, compute_features, feature_vector,
                       to_utc)
from .schemas import (Factor, Level, MaintenanceRiskRequest, MaintenanceRiskResponse, PackageContextRequest, PackageContextResponse, ReleaseIn, RiskScoreRequest,
                      RiskScoreResponse)

SERVING_PROFILES = ("release_only", "release_plus")


def serving_tag() -> str:
    """Which trained profile is served. Default `release_only` (the one evaluated and documented so far). Switch with
    V2_SERVING_PROFILE=release_plus only after training/compare_profiles.py recommends it."""
    profile = os.environ.get("V2_SERVING_PROFILE", "release_only")
    if profile not in SERVING_PROFILES:
        raise HTTPException(status_code=503, detail=f"V2_SERVING_PROFILE must be one of {SERVING_PROFILES}.")
    return f"release_stop_{profile}"


TAG = "release_stop_release_only"  # kept for imports; the served tag is serving_tag()
_core = APIRouter()    # served on /v2 and on the deprecated /v2/experimental alias
_extra = APIRouter()   # /v2 only
ROOT = Path(__file__).resolve().parent.parent
router = APIRouter(prefix="/v2", tags=["v2"])  # main route
legacy_router = APIRouter(prefix="/v2/experimental", tags=["v2-legacy-alias"], deprecated=True)  # old path, same handlers
_lock = threading.Lock()
_cache: dict = {}


def v2_dir(ecosystem: str = "npm") -> Path:
    base = Path(os.environ.get("MODEL_DIR", Path(__file__).resolve().parent.parent / "models"))
    if ecosystem.lower() == "maven":
        return Path(os.environ.get("MODEL_V2_MAVEN_DIR", base / "v2_maven"))
    return Path(os.environ.get("MODEL_V2_DIR", base / "v2"))


class ReleaseStopRequest(BaseModel):
    ecosystem: Literal["npm", "Maven"] = "npm"
    package: str = Field(min_length=1, max_length=300)
    releases: list[ReleaseIn] = Field(min_length=1, max_length=20000)
    as_of: Optional[datetime] = Field(None, description="Evaluation date (default: now, UTC).")


class ReleaseStopResponse(BaseModel):
    package: str
    ecosystem: str
    probability_no_stable_release_12m: float = Field(description="Calibrated probability; approximate, see calibration_method.")
    raw_model_probability: float
    predicted_stop: bool = Field(description="Raw probability >= the decision threshold chosen on validation.")
    active_at_as_of: bool = Field(description="At least one release in the 12 months before as_of. The model is much more informative for these.")
    reliability: Literal["high", "medium", "low"] = Field(
        default="medium",
        description="Rule-based heuristic (not a measured confidence): how much to trust this prediction, from history length, "
                    "recent activity and distance to the decision threshold. See reliability_reasons.")
    reliability_reasons: list[str] = Field(default_factory=list)
    decision_confidence: Literal["confident", "uncertain", "unavailable"] = Field(
        default="unavailable",
        description="From split conformal prediction. 'confident': only one outcome (stop or continue) remains plausible at the "
                    "target coverage. 'uncertain': the model cannot separate the outcomes for this package.")
    prediction_set: list[Literal["continue", "stop"]] = Field(default_factory=list)
    confidence_detail: Optional[dict] = Field(
        default=None, description="Target coverage and the coverage/accuracy actually measured on the diagnostic holdout.")
    top_factors: list[Factor]
    calibration_method: str
    model_version: str
    label_policy_version: str
    evaluation_status: str
    meaning: str
    warnings: list[str]


def _bundle(ecosystem: str = "npm"):
    eco = "maven" if ecosystem.lower() == "maven" else "npm"
    path = v2_dir(eco)
    tag = serving_tag()
    key = f"{eco}:{path}:{tag}"
    with _lock:
        if key not in _cache:
            model_file, meta_file = path / f"maintenance_{tag}.json", path / f"metadata_{tag}.json"
            if not (model_file.is_file() and meta_file.is_file()):
                raise HTTPException(status_code=503, detail=f"The v2 {'Maven' if eco == 'maven' else 'npm'} model is not installed.")
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            booster = xgb.Booster(); booster.load_model(str(model_file))
            if booster.feature_names != meta["features"] or meta.get("ecosystem", "npm") != eco:
                raise HTTPException(status_code=503, detail=f"v2 {eco} model does not match its metadata.")
            _cache[key] = (meta, booster)
        return _cache[key]


STATIC_WARNINGS = [
    "'Stop' means no stable release expected, not an unsafe package: stable, finished libraries can also stop.",
    "Uses release history only; GitHub activity is not used.",
    "Probabilities are approximate: on the most recent evaluated period, mid-range values (about 20-70%) differed from "
    "the observed stop rate by 5-20 points (npm: too high; Maven: too low). Use them to rank packages, not as exact odds."]


MAVEN_NOTE = ("Maven v2 model: about 1,000 repositories behind ~4,000 artifacts, so uncertainty is larger than for npm; on the "
              "diagnostic holdout it beat a simple rule only for artifacts released in the last 12 months, and mid-range "
              "probabilities under-estimated the stop rate. See /v2/model-info?ecosystem=Maven.")


RELIABILITY_NEAR_THRESHOLD = 0.15  # |raw - threshold| below this = close to a coin flip


def assess_reliability(feats: dict, n_releases: int, raw: float, threshold: float) -> tuple[str, list[str]]:
    """Transparent rule-based heuristic. Not a calibrated confidence: it only encodes known weak spots."""
    low, medium = [], []
    nan = lambda v: v is None or (isinstance(v, float) and math.isnan(v))  # noqa: E731
    if n_releases < 3:
        low.append("fewer than 3 distinct releases")
    if feats["releases_12m"] < 1:
        low.append("no release in the 12 months before as_of")
    if nan(feats["days_since_last_stable_release"]):
        low.append("no stable release in the known history")
    if not nan(feats["prerelease_share_12m"]) and feats["prerelease_share_12m"] >= 0.9 and feats["releases_12m"] >= 1:
        low.append("almost all recent releases are prereleases")
    if abs(raw - threshold) < RELIABILITY_NEAR_THRESHOLD:
        medium.append("probability is close to the decision threshold")
    if n_releases < 6:
        medium.append("short release history (fewer than 6 releases)")
    if not nan(feats["age_days"]) and feats["age_days"] < 365:
        medium.append("package is younger than one year")
    if low:
        return "low", low + medium
    return ("medium", medium) if medium else ("high", [])


def _dedupe(releases):
    """Same version listed twice (registry quirk, retried upload): keep the earliest date so it is counted once."""
    seen = {}
    for r in releases:
        key = r.version
        if key not in seen or to_utc(r.published_at) < to_utc(seen[key].published_at):
            seen[key] = r
    return list(seen.values())


def _predict(req: ReleaseStopRequest) -> ReleaseStopResponse:
    meta, booster = _bundle(req.ecosystem)
    as_of = to_utc(req.as_of) if req.as_of else datetime.now(timezone.utc)
    releases = _dedupe(req.releases)
    feats = compute_features([(r.version, r.published_at) for r in releases], as_of, None, req.ecosystem)
    if feats is None:
        raise HTTPException(status_code=422, detail=f"{req.package}: no release published before {as_of.isoformat()}")
    feats.update(compute_extra_features([(r.version, r.published_at) for r in releases], as_of, req.ecosystem))
    names = meta["features"]
    dm = xgb.DMatrix(np.array([feature_vector(feats, names)], dtype=float), feature_names=names)
    with _lock:
        raw = float(booster.predict(dm)[0])
        contrib = booster.predict(dm, pred_contribs=True)[0][:-1]
    cal = float(apply_calibration(meta.get("calibration"), np.array([raw]))[0])
    active = feats["releases_12m"] >= 1
    order = np.argsort(-np.abs(contrib))[:3]
    factors = [Factor(feature=names[i], label=FEATURE_LABELS[names[i]],
                      value=None if math.isnan(feats[names[i]]) else round(float(feats[names[i]]), 2),
                      contribution=round(float(contrib[i]), 4)) for i in order]
    warnings = list(STATIC_WARNINGS) + ([MAVEN_NOTE] if req.ecosystem == "Maven" else [])
    if not active:
        warnings.append("No release in the 12 months before as_of: almost all such packages stay silent, so this prediction adds little.")
    pre = feats["prerelease_share_12m"]
    if active and not math.isnan(pre) and pre >= 0.9:
        warnings.append("Almost all releases in the last 12 months are prereleases: 'stop' here means no stable release, and the "
                        "model showed no measurable advantage over a simple rule for such packages.")
    if len(releases) < 3:
        warnings.append("Fewer than 3 known releases: unreliable prediction.")
    if math.isnan(feats["days_since_last_stable_release"]):
        warnings.append("No stable (non-prerelease) release in the known history: the model rarely saw such packages, treat the result with caution.")
    if len(releases) < len(req.releases):
        warnings.append(f"{len(req.releases) - len(releases)} duplicate version entr{'y was' if len(req.releases) - len(releases) == 1 else 'ies were'} ignored.")
    conf = meta.get("confidence")
    if conf:
        pset = prediction_set(conf, cal, bool(active))
        chk = conf.get("holdout_check", {}).get("active_at_T" if active else "inactive_at_T", {})
        detail = {"method": "split conformal prediction", "target_coverage": conf["target_coverage"],
                  "measured_on_diagnostic_holdout": {k: chk.get(k) for k in ("rows", "coverage", "share_confident", "accuracy_when_confident")},
                  "note": "Measured on a later period that was inspected during development; not a guarantee."}
        confidence_fields = {"decision_confidence": decision_confidence(pset), "prediction_set": pset, "confidence_detail": detail}
    else:
        confidence_fields = {}
    reliability, reasons = assess_reliability(feats, len(releases), raw, meta["decision_threshold"])
    return ReleaseStopResponse(
        package=req.package, ecosystem=req.ecosystem, probability_no_stable_release_12m=round(cal, 4),
        raw_model_probability=round(raw, 4), predicted_stop=raw >= meta["decision_threshold"],
        active_at_as_of=bool(active), reliability=reliability, reliability_reasons=reasons, **confidence_fields, top_factors=factors,
        calibration_method=(meta.get("calibration") or {}).get("method", "raw"),
        model_version=meta["model_version"], label_policy_version=meta["label_policy_version"],
        evaluation_status=meta["evaluation_status"],
        meaning="Predicted probability of publishing no stable (non-prerelease) release in the next 365 days.",
        warnings=warnings)


@_core.post("/release-stop", response_model=ReleaseStopResponse)
@_extra.post("/maintenance-risk", response_model=ReleaseStopResponse, summary="Maintenance Risk")
def release_stop(req: ReleaseStopRequest):
    return _predict(req)


class ReleaseStopBatchRequest(BaseModel):
    items: list[ReleaseStopRequest] = Field(min_length=1, max_length=500)


class ReleaseStopBatchItem(BaseModel):
    index: int
    package: str
    result: Optional[ReleaseStopResponse] = None
    error: Optional[str] = None


class ReleaseStopBatchResponse(BaseModel):
    results: list[ReleaseStopBatchItem]
    failed: int


@_core.post("/release-stop/batch", response_model=ReleaseStopBatchResponse)
@_extra.post("/maintenance-risk/batch", response_model=ReleaseStopBatchResponse, summary="Maintenance Risk Batch")
def release_stop_batch(batch: ReleaseStopBatchRequest):
    """Up to 500 packages. One bad item (e.g. no release before as_of) never fails the whole scan."""
    for eco in {i.ecosystem for i in batch.items}:
        _bundle(eco)  # a missing model is a request-level 503, not 500 per-item errors
    out, failed = [], 0
    for i, item in enumerate(batch.items):
        try:
            out.append(ReleaseStopBatchItem(index=i, package=item.package, result=_predict(item)))
        except HTTPException as exc:
            failed += 1
            out.append(ReleaseStopBatchItem(index=i, package=item.package, error=str(exc.detail)))
    return ReleaseStopBatchResponse(results=out, failed=failed)



# ------------------------------------------------------------------ model info / evaluation
def reports_dir(ecosystem: str = "npm") -> Path:
    if ecosystem.lower() == "maven":
        return Path(os.environ.get("V2_REPORTS_MAVEN_DIR", ROOT / "reports" / "v2_maven"))
    return Path(os.environ.get("V2_REPORTS_DIR", ROOT / "reports" / "v2"))


def data_dir() -> Path:
    return Path(os.environ.get("V2_DATA_DIR", ROOT / "data" / "v2"))


def _frozen(ecosystem: str = "npm") -> Optional[dict]:
    f = v2_dir(ecosystem) / "FROZEN.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


@_extra.get("/model-info", summary="Model Info")
def model_info(ecosystem: Literal["npm", "Maven"] = "npm"):
    meta, _ = _bundle(ecosystem)
    fz = _frozen(ecosystem)
    return {
        "model_version": meta["model_version"], "trained_at": meta.get("trained_at"),
        "label_policy_version": meta["label_policy_version"], "label_policy": LABEL_POLICY_V2_TEXT,
        "target": "y_release_stop: no stable (non-prerelease) release in the 365 days after the prediction date",
        "ecosystem": ecosystem, "features": meta["features"], "decision_threshold": meta["decision_threshold"],
        "calibration": meta.get("calibration"), "evaluation_status": meta["evaluation_status"],
        "frozen": None if fz is None else {"frozen_at": fz["frozen_at"], "first_clean_window": fz["first_clean_window"]},
        "limitations": [
            "'Stop' means no stable release expected, not an unsafe package: finished libraries can also stop.",
            "Trained on popular npm packages (npm model) or a small Maven sample (Maven model); other ecosystems are not supported.",
            "Release history only: GitHub activity added nothing clear for this target.",
            "Evaluated only on a diagnostic holdout that was inspected during development, and not yet validated against human labels.",
            "Probabilities are approximate (calibration drift observed on the latest period); use them to rank, not as exact odds.",
            "No advantage over a simple rule for packages whose recent releases are almost all prereleases.",
        ],
    }


@_extra.get("/model-evaluation", summary="Model Evaluation")
def model_evaluation(ecosystem: Literal["npm", "Maven"] = "npm"):
    """Held-out metrics written by training/train_v2.py, plus any frozen-window evaluations."""
    meta, _ = _bundle(ecosystem)
    f = reports_dir(ecosystem) / "metrics_v2.json"
    if not f.is_file():
        raise HTTPException(status_code=404, detail="v2 evaluation metrics are not bundled.")
    frozen_reports = {p.name: json.loads(p.read_text(encoding="utf-8"))
                      for p in sorted(reports_dir(ecosystem).glob("frozen_evaluation_T*.json"))}
    return {"model_version": meta["model_version"], "evaluation_status": meta["evaluation_status"],
            "metrics": json.loads(f.read_text(encoding="utf-8")), "frozen_window_evaluations": frozen_reports,
            "note": "Binary v2 scores are not comparable with the v1 3-class macro-F1; compare with the baselines inside `metrics`."}


# ------------------------------------------------------------------ contextual risk score
# Placeholder policy: the contextual score was designed around a low/medium/high maintenance level (v1).
# v2 gives a probability, mapped to a level with these cut-offs. Not tuned or validated: adjust deliberately.
MAINTENANCE_LEVEL_CUTOFFS = (0.35, 0.65)


def level_from_probability(p: float) -> Level:
    return "low" if p < MAINTENANCE_LEVEL_CUTOFFS[0] else "medium" if p < MAINTENANCE_LEVEL_CUTOFFS[1] else "high"


def predict_v1_compat(item: MaintenanceRiskRequest) -> MaintenanceRiskResponse:
    """Answer a v1 request (v1 response shape) with the v2 model. npm only; the caller handles other ecosystems.

    level      = placeholder cut-offs on the calibrated stop probability (not validated).
    Static caveats are left out of `warnings` (they live in /v2/model-info and the docs).
    probabilities / class_scores: low = 1-p, high = p, medium = 0 (v2 has no separate 'medium' class).
    deprecated = True keeps the v1 override to 'high'.
    """
    r = _predict(ReleaseStopRequest(ecosystem=item.ecosystem, package=item.package, releases=item.releases, as_of=item.as_of))
    p = r.probability_no_stable_release_12m
    override = bool(item.deprecated)
    level: Level = "high" if override else level_from_probability(p)
    probs = {"low": round(1 - p, 4), "medium": 0.0, "high": round(p, 4)}
    # Only package-specific warnings: the scan service copies every warning of every package into the scan report,
    # so the static caveats (see /v2/model-info) are not repeated per package.
    warnings = [w for w in r.warnings if w not in STATIC_WARNINGS and w != MAVEN_NOTE]
    if override:
        warnings.append("Package flagged deprecated: level forced to 'high' (probabilities are the model's, unchanged).")
    return MaintenanceRiskResponse(package=item.package, ecosystem=item.ecosystem, level=level, probabilities=probs,
                                   class_scores=probs, top_factors=r.top_factors, deprecated_override=override,
                                   model_version=r.model_version, warnings=warnings)


class V2RiskScoreRequest(RiskScoreRequest):
    maintenance_stop_probability: Optional[float] = Field(
        None, ge=0, le=1, description="probability_no_stable_release_12m from /v2/maintenance-risk. "
        "Mapped to low/medium/high (<0.35 / <0.65 / otherwise) unless `maintenance_risk` is given.")


class V2RiskScoreResponse(RiskScoreResponse):
    maintenance_level_used: Optional[Level] = None
    warnings: list[str] = []


@_extra.post("/risk-score", response_model=V2RiskScoreResponse, summary="Score")
def score(req: V2RiskScoreRequest):
    from .scoring import risk_score  # shared with v1: the scoring weights are unchanged
    level, warnings = req.maintenance_risk, []
    if level is None and req.maintenance_stop_probability is not None:
        level = level_from_probability(req.maintenance_stop_probability)
        warnings.append("maintenance level derived from the v2 stop probability with placeholder cut-offs "
                        f"{MAINTENANCE_LEVEL_CUTOFFS}; they are not validated.")
    base = RiskScoreRequest(**req.model_dump(exclude={"maintenance_stop_probability"}) | {"maintenance_risk": level})
    out = risk_score(base)
    return V2RiskScoreResponse(**out.model_dump(), maintenance_level_used=level, warnings=warnings)


# ------------------------------------------------------------------ package context (deps.dev)
@_extra.post("/package-context", response_model=PackageContextResponse, summary="Package Context")
async def package_context(req: PackageContextRequest):
    """Package metadata from deps.dev (same behaviour as v1); OSV lookups belong to veille-vulnerabilites."""
    system = "NPM" if req.ecosystem == "npm" else "MAVEN"
    warnings, data = [], None
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True,
                                     headers={"User-Agent": "Vulnexus-ai-prediction-service/0.2"}) as client:
            r = await client.get(f"https://api.deps.dev/v3/systems/{system}/packages/"
                                 f"{quote(req.package, safe='')}/versions/{quote(req.version, safe='')}")
        if r.is_error:
            warnings.append("deps.dev metadata is not available for this version.")
        else:
            data = r.json()
    except Exception:
        warnings.append("deps.dev metadata is not available for this version.")
    return PackageContextResponse(package=req.package, version=req.version, ecosystem=req.ecosystem,
                                  deps_dev=data, warnings=warnings)


# ------------------------------------------------------------------ protected retraining
_train_lock = threading.Lock()
_train_state: dict = {"status": "idle", "started_at": None, "completed_at": None, "model_version": None, "error": None}


def _run_v2_training():
    models, reports = v2_dir(), reports_dir()
    stage_m, stage_r = models.parent / ".v2_staging_models", reports.parent / ".v2_staging_reports"
    try:
        for d in (stage_m, stage_r):
            shutil.rmtree(d, ignore_errors=True)
        res = subprocess.run(
            [sys.executable, str(ROOT / "training" / "train_v2.py"), "--data-dir", str(data_dir()),
             "--models-dir", str(stage_m), "--reports-dir", str(stage_r),
             "--bootstrap", os.environ.get("V2_TRAIN_BOOTSTRAP", "1000")],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=7200, check=False)
        if res.returncode:
            _train_state.update(status="failed", error=(res.stderr or res.stdout)[-4000:]); return
        meta = json.loads((stage_m / f"metadata_{serving_tag()}.json").read_text(encoding="utf-8"))
        booster = xgb.Booster(); booster.load_model(str(stage_m / f"maintenance_{serving_tag()}.json"))
        if booster.feature_names != meta["features"]:
            raise RuntimeError("new model does not match its metadata; live model kept")
        for src, dst in ((stage_m, models), (stage_r, reports)):   # publish only after the new model loads
            dst.mkdir(parents=True, exist_ok=True)
            for f in sorted(src.iterdir()):
                os.replace(f, dst / f.name)
        with _lock:
            _cache.clear()
        _train_state.update(status="completed", completed_at=datetime.now(timezone.utc).isoformat(),
                            model_version=meta["model_version"], error=None)
    except Exception as exc:
        _train_state.update(status="failed", error=str(exc)[:4000])
    finally:
        shutil.rmtree(stage_m, ignore_errors=True); shutil.rmtree(stage_r, ignore_errors=True)
        _train_lock.release()


@_extra.post("/train", status_code=202, summary="Start Training")
def start_training(request: Request, background_tasks: BackgroundTasks):
    """Retrain offline-style from data/v2. Disabled unless TRAINING_API_KEY and ENABLE_V2_TRAINING=true are set,
    protected by X-Training-Key, and refused once the model is frozen (the freeze is the pre-registered evaluation)."""
    key = os.environ.get("TRAINING_API_KEY")
    if not key:
        raise HTTPException(status_code=503, detail="Training endpoint is disabled: TRAINING_API_KEY is not configured.")
    if not secrets.compare_digest(request.headers.get("X-Training-Key", ""), key):
        raise HTTPException(status_code=401, detail="Invalid training key.")
    if os.environ.get("ENABLE_V2_TRAINING", "").strip().lower() != "true":
        raise HTTPException(status_code=503, detail="v2 training is disabled (set ENABLE_V2_TRAINING=true to enable it).")
    if _frozen() is not None:
        raise HTTPException(status_code=409, detail="The v2 model is frozen (models/v2/FROZEN.json): retraining would "
                            "invalidate the pre-registered evaluation. Remove the freeze deliberately first.")
    if not all((data_dir() / f).is_file() for f in ("dataset_train.csv", "dataset_validation.csv", "dataset_test.csv",
                                                      "dataset_info_v2.json")):
        raise HTTPException(status_code=503, detail="v2 datasets are not available in this deployment.")
    if not _train_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Training is already running.")
    _train_state.update(status="running", started_at=datetime.now(timezone.utc).isoformat(), completed_at=None,
                        model_version=None, error=None)
    background_tasks.add_task(_run_v2_training)
    return {"status": "accepted", "status_url": "/v2/train/status"}


@_extra.get("/train/status", summary="Training Status")
def training_status():
    return _train_state


router.include_router(_core)
router.include_router(_extra)
legacy_router.include_router(_core)

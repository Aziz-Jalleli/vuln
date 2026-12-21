"""Service de prédiction IA (FastAPI).

    GET  /health
    GET  /v1/model-info
    POST /v1/maintenance-risk          un paquet
    POST /v1/maintenance-risk/batch    jusqu'à 500 paquets (un scan complet)
    POST /v1/risk-score                score de risque contextuel d'une vulnérabilité
"""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import threading
import asyncio
import socket
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException, Request, BackgroundTasks

from .model import MaintenanceModel, NoReleaseError
from .schemas import (BatchRequest, BatchResponse, MaintenanceRiskRequest, MaintenanceRiskResponse,
                      PackageContextRequest, PackageContextResponse, RiskScoreRequest, RiskScoreResponse)
from .scoring import risk_score
from .router_v2 import legacy_router as v2_legacy_router, predict_v1_compat, router as v2_router
from .admin_ops import router as admin_ops_router


async def _eureka_registration_loop(stop_event: asyncio.Event):
    server_url = os.environ.get("EUREKA_SERVER_URL", "").rstrip("/")
    if not server_url:
        return
    app_name = os.environ.get("EUREKA_APP_NAME", "RISK-PREDICTION").upper()
    hostname = os.environ.get("EUREKA_INSTANCE_HOSTNAME", "risk-prediction")
    port = int(os.environ.get("EUREKA_INSTANCE_PORT", "8000"))
    instance_id = os.environ.get("EUREKA_INSTANCE_ID", f"{hostname}:{port}")
    try:
        ip_address = socket.gethostbyname(hostname)
    except OSError:
        ip_address = hostname
    instance = {
        "instance": {
            "instanceId": instance_id,
            "hostName": hostname,
            "app": app_name,
            "ipAddr": ip_address,
            "status": "UP",
            "overriddenStatus": "UNKNOWN",
            "port": {"$": port, "@enabled": "true"},
            "securePort": {"$": 443, "@enabled": "false"},
            "vipAddress": hostname,
            "secureVipAddress": hostname,
            "homePageUrl": f"http://{hostname}:{port}/",
            "statusPageUrl": f"http://{hostname}:{port}/health",
            "healthCheckUrl": f"http://{hostname}:{port}/health",
            "leaseInfo": {"renewalIntervalInSecs": 30, "durationInSecs": 90},
            "dataCenterInfo": {
                "@class": "com.netflix.appinfo.InstanceInfo$DefaultDataCenterInfo",
                "name": "MyOwn",
            },
            "metadata": {"management.port": str(port)},
        }
    }
    registration_url = f"{server_url}/apps/{app_name}"
    heartbeat_url = f"{registration_url}/{instance_id}"
    async with httpx.AsyncClient(timeout=5.0, headers={"Accept": "application/json"}) as client:
        while not stop_event.is_set():
            try:
                response = await client.post(registration_url, json=instance)
                response.raise_for_status()
                while not stop_event.is_set():
                    try:
                        await asyncio.wait_for(stop_event.wait(), timeout=30)
                        break
                    except asyncio.TimeoutError:
                        heartbeat = await client.put(heartbeat_url)
                        if heartbeat.status_code == 404:
                            break
                        heartbeat.raise_for_status()
                if stop_event.is_set():
                    await client.delete(heartbeat_url)
                    return
            except asyncio.CancelledError:
                raise
            except Exception:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=5)
                except asyncio.TimeoutError:
                    pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.model = MaintenanceModel()
    app.state.training = {"status": "idle", "started_at": None, "completed_at": None,
                          "model_version": None, "test_macro_f1": None, "error": None}
    stop_eureka = asyncio.Event()
    registration_task = asyncio.create_task(_eureka_registration_loop(stop_eureka))
    try:
        yield
    finally:
        stop_eureka.set()
        await registration_task


app = FastAPI(title="Service de prédiction IA", version="0.1.0", lifespan=lifespan)
app.include_router(v2_router)  # v2 main route (/v2/release-stop); v1 endpoints unchanged
app.include_router(v2_legacy_router)  # deprecated alias /v2/experimental/*
app.include_router(admin_ops_router)
ROOT = Path(__file__).resolve().parent.parent
_training_lock = threading.Lock()


def _run_training(app: FastAPI):
    state = app.state.training
    try:
        training_scripts = [ROOT / "training" / "train.py"]
        if (ROOT / "data" / "dataset_maven_train.csv").exists() and (ROOT / "data" / "dataset_maven_test.csv").exists():
            training_scripts.append(ROOT / "training" / "train_maven.py")
        for script in training_scripts:
            result = subprocess.run(
                [sys.executable, str(script)], cwd=ROOT,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=3600, check=False,
            )
            if result.returncode:
                state.update(status="failed", error=(result.stderr or result.stdout)[-4000:])
                return
        # Replace the live model only after the new artifacts load successfully.
        new_model = MaintenanceModel()
        app.state.model = new_model
        state.update(status="completed", completed_at=datetime.now(timezone.utc).isoformat(),
                     model_version=new_model.version, test_macro_f1=new_model.meta["test_macro_f1"],
                     error=None)
    except Exception as exc:
        state.update(status="failed", error=str(exc)[:4000])
    finally:
        _training_lock.release()


def _model(request: Request) -> MaintenanceModel:
    return request.app.state.model


@app.get("/health")
def health(request: Request):
    m = _model(request)
    try:
        from .router_v2 import _bundle
        v2_version = _bundle()[0]["model_version"]
    except Exception:
        v2_version = None
    return {"status": "ok", "model_loaded": True, "model_version": m.version,
            "v2_model_loaded": v2_version is not None, "v2_model_version": v2_version}


@app.get("/v1/model-info")
def model_info(request: Request):
    model = _model(request)
    m = model.meta
    limitations = [
        "Les données OSV/deps.dev servent au contexte sécurité, pas aux étiquettes historiques du modèle de maintenance.",
        "'high' signifie une absence de maintenance attendue, pas un danger de sécurité.",
        "SBOM est un format d'entrée : les résultats de maintenance sont calculés par écosystème de chaque composant.",
        "Modèle entraîné sur des paquets npm populaires (échantillon npm-high-impact) : les résultats ne s'appliquent pas forcément aux petits paquets.",
    ]
    if "maven" in model.models:
        limitations.append("Le modèle Maven est entraîné sur un petit échantillon et faiblement validé : résultats indicatifs seulement.")
    if "maven" not in model.models:
        limitations.append("Aucun modèle Maven entraîné n'est installé; les requêtes Maven utilisent le fallback npm non validé.")
    if "issues_opened_12m" not in model.feature_names:
        limitations.append("Ce modèle n'a pas encore été entraîné avec les caractéristiques historiques des issues GitHub.")
    if "prs_merged_12m" not in model.feature_names:
        limitations.append("Ce modèle n'a pas encore été entraîné avec le nombre historique de pull requests fusionnées.")
    if "release_pr_follow_rate_12m" not in model.feature_names:
        limitations.append("Ce modèle n'a pas encore été entraîné avec la part historique des versions précédées d'une PR fusionnée.")
    if _v1_uses_v2():
        limitations.insert(0, "npm predictions on the v1 URLs are computed by the v2 model (v1-compatible response shape; "
                              "see /v2/model-info). The fields below describe the legacy v1 model, still used for Maven.")
    return {
        "model_version": m["model_version"],
        "trained_at": m["trained_at"],
        "trained_on": m["trained_on"],
        "labels": m["labels"],
        "features": m["features"],
        "test_macro_f1": m["test_macro_f1"],
        "dataset": m["dataset"],
        "limitations": limitations,
        "ecosystem_models": model.model_info(),
    }


@app.get("/v1/model-evaluation")
def model_evaluation(request: Request, ecosystem: str | None = None):
    """Return held-out evaluation metrics for the installed ecosystem models."""
    model = _model(request)
    report_files = {"npm": ROOT / "reports" / "metrics.json",
                    "maven": ROOT / "reports" / "metrics_maven.json"}
    scan_profiles_path = ROOT / "reports" / "metrics_scan_profiles.json"
    scan_profiles = json.loads(scan_profiles_path.read_text(encoding="utf-8")) if scan_profiles_path.is_file() else {}

    def evaluation_for(name: str):
        bundle = model.models.get(name)
        if bundle is None:
            raise HTTPException(status_code=404, detail=f"No trained {name} model is installed.")
        report_path = report_files[name]
        if not report_path.is_file():
            raise HTTPException(status_code=404, detail=f"Evaluation metrics for {name} are not bundled.")
        metrics = json.loads(report_path.read_text(encoding="utf-8"))
        return {"ecosystem": name, "model_version": bundle.meta["model_version"],
                "trained_at": bundle.meta.get("trained_at"), "metrics": metrics,
                "scan_profiles": {key: value for key, value in scan_profiles.get("scan_profiles", {}).items()
                                  if key == name or key.startswith(name + "_")}}

    if ecosystem is not None:
        name = ecosystem.strip().lower()
        if name not in report_files:
            raise HTTPException(status_code=400, detail="ecosystem must be 'npm' or 'maven'.")
        return evaluation_for(name)
    return {"evaluations": [evaluation_for(name) for name in ("npm", "maven") if name in model.models]}


def _v1_uses_v2() -> bool:
    """v1 URLs answer npm requests with the v2 model unless V1_USES_V2=false (rollback switch)."""
    return os.environ.get("V1_USES_V2", "true").strip().lower() != "false"


def _v1_maven_uses_v2() -> bool:
    """Off by default: enable only after the Maven v2 evaluation justifies it (V1_MAVEN_USES_V2=true)."""
    return os.environ.get("V1_MAVEN_USES_V2", "false").strip().lower() == "true"


def _predict(model: MaintenanceModel, item: MaintenanceRiskRequest) -> MaintenanceRiskResponse:
    if (item.ecosystem == "npm" and _v1_uses_v2()) or (item.ecosystem == "Maven" and _v1_maven_uses_v2()):
        try:
            return predict_v1_compat(item)
        except HTTPException as exc:
            if exc.status_code == 422:
                raise
            fallback = model.predict(item)  # v2 model unavailable: keep serving with the v1 model, say so
            fallback.warnings.append("v2 model unavailable: this answer comes from the legacy v1 model.")
            return fallback
    try:
        return model.predict(item)
    except NoReleaseError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/v1/maintenance-risk", response_model=MaintenanceRiskResponse)
def maintenance_risk(item: MaintenanceRiskRequest, request: Request):
    return _predict(_model(request), item)


@app.post("/v1/maintenance-risk/batch", response_model=BatchResponse)
def maintenance_risk_batch(batch: BatchRequest, request: Request):
    model = _model(request)
    return BatchResponse(results=[_predict(model, it) for it in batch.items])


@app.post("/v1/risk-score", response_model=RiskScoreResponse)
def score(req: RiskScoreRequest):
    return risk_score(req)


@app.post("/v1/package-context", response_model=PackageContextResponse)
async def package_context(req: PackageContextRequest):
    """Look up package metadata in deps.dev; OSV lookups belong to veille-vulnerabilites."""
    system = "NPM" if req.ecosystem == "npm" else "MAVEN"
    warnings = []
    async with httpx.AsyncClient(timeout=15, follow_redirects=True,
                                 headers={"User-Agent": "Vulnexus-ai-prediction-service/0.1"}) as client:
        name, version = quote(req.package, safe=""), quote(req.version, safe="")
        deps_task = client.get(f"https://api.deps.dev/v3/systems/{system}/packages/{name}/versions/{version}")
        try:
            deps_response = await deps_task
        except Exception as exception:
            deps_response = exception
    deps_data = None
    if isinstance(deps_response, Exception) or (not isinstance(deps_response, Exception) and deps_response.is_error):
        warnings.append("Les métadonnées deps.dev ne sont pas disponibles pour cette version.")
    else:
        deps_data = deps_response.json()
    return PackageContextResponse(package=req.package, version=req.version, ecosystem=req.ecosystem,
                                  deps_dev=deps_data, warnings=warnings)


@app.post("/v1/train", status_code=202)
def start_training(request: Request, background_tasks: BackgroundTasks):
    """Start a protected background retrain using the checked-in train/test CSVs."""
    configured_key = os.environ.get("TRAINING_API_KEY")
    if not configured_key:
        raise HTTPException(status_code=503, detail="Training endpoint is disabled: TRAINING_API_KEY is not configured.")
    supplied_key = request.headers.get("X-Training-Key", "")
    if not secrets.compare_digest(supplied_key, configured_key):
        raise HTTPException(status_code=401, detail="Invalid training key.")
    if os.environ.get("ENABLE_V1_TRAINING", "").strip().lower() != "true":
        raise HTTPException(
            status_code=503,
            detail="Training endpoint is disabled: it retrains the deprecated v1 label policy and publishes a score "
                   "measured on an already-inspected holdout. Retrain offline with training/train_v2.py "
                   "(set ENABLE_V1_TRAINING=true only to deliberately re-enable the v1 retrain).")
    if not (ROOT / "data" / "dataset_train.csv").exists() or not (ROOT / "data" / "dataset_test.csv").exists():
        raise HTTPException(status_code=503, detail="Training datasets are not available in this deployment.")
    if not _training_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Training is already running.")
    request.app.state.training = {
        "status": "running", "started_at": datetime.now(timezone.utc).isoformat(),
        "completed_at": None, "model_version": None, "test_macro_f1": None, "error": None,
    }
    background_tasks.add_task(_run_training, request.app)
    return {"status": "accepted", "status_url": "/v1/train/status"}


@app.get("/v1/train/status")
def training_status(request: Request):
    return request.app.state.training

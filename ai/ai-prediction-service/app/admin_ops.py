"""Admin-only, bounded data and candidate-model operations.

Jobs are deliberately isolated from the serving model: collection writes raw data,
dataset builds are versioned, and training artifacts remain under /srv/candidates.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("DATA_DIR", ROOT / "data"))
BUILDS = DATA / "admin-builds"
CANDIDATES = Path(os.environ.get("CANDIDATE_DIR", ROOT / "candidates"))
router = APIRouter(prefix="/v2/admin", tags=["Model operations (admin)"])
_lock = threading.Lock()
_state: dict = {"status": "idle", "job_id": None, "operation": None, "ecosystem": None,
                "step": None, "started_at": None, "completed_at": None, "dataset_id": None,
                "candidate_path": None, "log": [], "error": None}


class CollectRequest(BaseModel):
    ecosystem: Literal["npm", "maven"]
    limit: int = Field(default=1000, ge=1, le=20000)


class DatasetRequest(BaseModel):
    ecosystem: Literal["npm", "maven"]


class CandidateTrainRequest(BaseModel):
    ecosystem: Literal["npm", "maven"]
    dataset_id: str = Field(pattern=r"^(npm|maven)-[0-9a-f]{12}$")


def _authorize(key: str | None) -> None:
    expected = os.environ.get("TRAINING_API_KEY", "")
    if not expected:
        raise HTTPException(status_code=503, detail="Admin model operations are disabled: set TRAINING_API_KEY in .env.")
    if not key or not secrets.compare_digest(key, expected):
        raise HTTPException(status_code=401, detail="Invalid admin operations key.")


def _start(operation: str, ecosystem: str, fn, **initial):
    if not _lock.acquire(blocking=False):
        active_operation = _state.get("operation") or "data/training"
        active_ecosystem = _state.get("ecosystem") or "unknown ecosystem"
        active_step = _state.get("step") or "working"
        active_job = _state.get("job_id")
        job_ref = f" (job {active_job})" if active_job else ""
        raise HTTPException(
            status_code=409,
            detail=(f"A {active_operation} job for {active_ecosystem} is still running: "
                    f"{active_step}{job_ref}. Wait for it to finish before starting another job."),
        )
    try:
        job_id = uuid4().hex[:12]
        state = {
            "status": "running", "job_id": job_id, "operation": operation, "ecosystem": ecosystem,
            "step": "Starting", "started_at": datetime.now(timezone.utc).isoformat(), "completed_at": None,
            "dataset_id": None, "candidate_path": None, "log": [], "error": None,
        }
        # Request-specific values (for example dataset_id on training) override defaults.
        state.update(initial)
        _state.clear()
        _state.update(state)
        threading.Thread(target=_run, args=(fn,), daemon=True, name=f"vulnexus-{operation}-{job_id}").start()
    except Exception:
        # A failure before the worker starts must not leave the single-job lock held forever.
        _state.update(status="failed", step="Failed to start", completed_at=datetime.now(timezone.utc).isoformat())
        _lock.release()
        raise
    return {"status": "accepted", "job_id": job_id, "status_url": "/v2/admin/status"}


def _run(fn):
    try:
        result = fn()
        _state.update(status="completed", step="Complete", completed_at=datetime.now(timezone.utc).isoformat(), **result)
    except Exception as exc:
        _state.update(status="failed", step="Failed", completed_at=datetime.now(timezone.utc).isoformat(), error=str(exc)[:4000])
    finally:
        _lock.release()


def _log(message: str):
    lines = _state.setdefault("log", [])
    lines.append(message.rstrip()[:1200])
    del lines[:-100]


def _command(label: str, args: list[str]) -> None:
    _state["step"] = label
    _log(f"$ {' '.join(args)}")
    proc = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", bufsize=1)
    assert proc.stdout is not None
    for line in proc.stdout:
        _log(line)
    code = proc.wait()
    if code:
        raise RuntimeError(f"{label} exited with code {code}. See job log for the last output.")


def _collect(ecosystem: str, limit: int):
    py = sys.executable
    training = ROOT / "training"
    if not os.environ.get("GITHUB_TOKEN"):
        raise RuntimeError("GITHUB_TOKEN is not configured in the risk-prediction container environment.")
    if ecosystem == "npm":
        steps = [
            ("Collect npm release history", [py, str(training / "collect_npm.py"), "--n", str(limit)]),
            ("Collect GitHub activity", [py, str(training / "collect_github_activity.py"), "--ecosystem", "npm", "--limit", str(limit)]),
            ("Collect GitHub issues", [py, str(training / "collect_github_issues.py"), "--ecosystem", "npm", "--limit", str(limit)]),
            ("Link releases to pull requests", [py, str(training / "collect_release_pr_links.py"), "--limit", str(limit)]),
        ]
    else:
        steps = [
            ("Discover Maven coordinates on GitHub", [py, str(training / "collect_maven_candidates_github.py"), "--max-repositories", str(limit), "--max-coordinates", str(limit)]),
            ("Collect Maven release history", [py, str(training / "collect_maven.py"), "--limit", str(limit)]),
            ("Collect Maven GitHub activity", [py, str(training / "collect_github_activity.py"), "--ecosystem", "maven", "--limit", str(limit)]),
            ("Collect Maven GitHub issues", [py, str(training / "collect_github_issues.py"), "--ecosystem", "maven", "--limit", str(limit)]),
        ]
    for label, args in steps:
        _command(label, args)
    return {}


@router.post("/collect", status_code=202)
def collect(body: CollectRequest, x_training_key: str | None = Header(default=None)):
    _authorize(x_training_key)
    return _start("collect", body.ecosystem, lambda: _collect(body.ecosystem, body.limit), limit=body.limit)


def _build(ecosystem: str):
    dataset_id = f"{ecosystem}-{uuid4().hex[:12]}"
    out = BUILDS / dataset_id
    _command("Validate raw data and build dataset", [sys.executable, str(ROOT / "training" / "build_dataset_v2.py"),
             "--data-dir", str(DATA), "--ecosystem", ecosystem, "--out-dir", str(out)])
    info_path = out / "dataset_info_v2.json"
    if not info_path.is_file():
        raise RuntimeError("Dataset builder finished without dataset_info_v2.json.")
    info = json.loads(info_path.read_text(encoding="utf-8"))
    if info.get("ecosystem") != ecosystem or not info.get("splits", {}).get("train", {}).get("rows"):
        raise RuntimeError("Built dataset is empty or its ecosystem metadata does not match.")
    _state["dataset_id"] = dataset_id
    _log(f"Built {ecosystem} dataset {dataset_id}: {info['splits']['train']['rows']} training rows.")
    return {"dataset_id": dataset_id, "dataset_summary": info.get("splits")}


@router.post("/build-dataset", status_code=202)
def build_dataset(body: DatasetRequest, x_training_key: str | None = Header(default=None)):
    _authorize(x_training_key)
    return _start("build-dataset", body.ecosystem, lambda: _build(body.ecosystem))


def _train_candidate(ecosystem: str, dataset_id: str):
    if not dataset_id.startswith(ecosystem + "-"):
        raise RuntimeError("Dataset ecosystem does not match the selected training ecosystem.")
    dataset = (BUILDS / dataset_id).resolve()
    if dataset.parent != BUILDS.resolve() or not all((dataset / f).is_file() for f in
            ("dataset_train.csv", "dataset_validation.csv", "dataset_test.csv", "dataset_info_v2.json")):
        raise RuntimeError("Dataset not found. Build a dataset first.")
    info = json.loads((dataset / "dataset_info_v2.json").read_text(encoding="utf-8"))
    if info.get("ecosystem") != ecosystem:
        raise RuntimeError("Dataset metadata ecosystem mismatch.")
    candidate_id = f"{ecosystem}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:6]}"
    staging = CANDIDATES / f".{candidate_id}.staging"
    final = CANDIDATES / candidate_id
    try:
        _command("Train and evaluate isolated candidate", [sys.executable, str(ROOT / "training" / "train_v2.py"),
                 "--data-dir", str(dataset), "--models-dir", str(staging / "models"), "--reports-dir", str(staging / "reports"),
                 "--bootstrap", os.environ.get("V2_TRAIN_BOOTSTRAP", "1000")])
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    metadata = list((staging / "models").glob("metadata_*.json"))
    if not metadata:
        shutil.rmtree(staging, ignore_errors=True)
        raise RuntimeError("Training did not produce model metadata.")
    candidate_info = {"candidate_id": candidate_id, "ecosystem": ecosystem, "dataset_id": dataset_id,
                      "trained_at": datetime.now(timezone.utc).isoformat(), "models": []}
    metrics_path = staging / "reports" / "metrics_v2.json"
    metrics = json.loads(metrics_path.read_text(encoding="utf-8")) if metrics_path.is_file() else {}
    for path in metadata:
        item = json.loads(path.read_text(encoding="utf-8"))
        tag = path.stem.removeprefix("metadata_")
        run = metrics.get("runs", {}).get(tag, {})
        candidate_info["models"].append({"model_version": item.get("model_version"), "profile": tag,
            "validation_macro_f1": run.get("validation", {}).get("models", {}).get("xgboost", {}).get("macro_f1"),
            "diagnostic_holdout_macro_f1": run.get("diagnostic_holdout", {}).get("models", {}).get("xgboost", {}).get("macro_f1")})
    (staging / "candidate.json").write_text(json.dumps(candidate_info, indent=2) + "\n", encoding="utf-8")
    final.parent.mkdir(parents=True, exist_ok=True)
    os.replace(staging, final)
    _state["candidate_path"] = str(final.relative_to(ROOT)) if final.is_relative_to(ROOT) else candidate_id
    _log("Candidate saved separately. The production model was not changed; review the report before promotion.")
    return {"candidate_id": candidate_id, "candidate_path": _state["candidate_path"], "candidate_models": candidate_info["models"]}


@router.post("/train-candidate", status_code=202)
def train_candidate(body: CandidateTrainRequest, x_training_key: str | None = Header(default=None)):
    _authorize(x_training_key)
    return _start("train-candidate", body.ecosystem,
                  lambda: _train_candidate(body.ecosystem, body.dataset_id), dataset_id=body.dataset_id)


@router.get("/status")
def job_status(x_training_key: str | None = Header(default=None)):
    _authorize(x_training_key)
    return dict(_state)


@router.get("/candidates")
def list_candidates(x_training_key: str | None = Header(default=None)):
    _authorize(x_training_key)
    rows = []
    if CANDIDATES.exists():
        for path in sorted(CANDIDATES.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            metadata = path / "candidate.json"
            if path.is_dir() and metadata.is_file():
                try:
                    rows.append(json.loads(metadata.read_text(encoding="utf-8")))
                except (OSError, json.JSONDecodeError):
                    continue
    return rows[:30]


@router.get("/datasets")
def list_datasets(x_training_key: str | None = Header(default=None)):
    _authorize(x_training_key)
    rows = []
    if BUILDS.exists():
        for path in sorted(BUILDS.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            metadata = path / "dataset_info_v2.json"
            if path.is_dir() and metadata.is_file():
                try:
                    info = json.loads(metadata.read_text(encoding="utf-8"))
                    rows.append({"dataset_id": path.name, "ecosystem": info.get("ecosystem"),
                                 "collected_at": info.get("collected_at"), "splits": info.get("splits", {}),
                                 "label_policy_version": info.get("label_policy_version")})
                except (OSError, json.JSONDecodeError):
                    continue
    return rows[:50]


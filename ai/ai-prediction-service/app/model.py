"""Load ecosystem-specific XGBoost models and predict maintenance activity."""
from __future__ import annotations

import json
import math
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import xgboost as xgb

from .features import FEATURE_LABELS, FEATURE_NAMES, LABELS, compute_features, feature_vector, to_utc
from .schemas import Factor, MaintenanceRiskRequest, MaintenanceRiskResponse

MODEL_DIR = Path(os.environ.get("MODEL_DIR", Path(__file__).resolve().parent.parent / "models"))


class NoReleaseError(ValueError):
    """Aucune version publiée à la date d'évaluation."""


@dataclass
class ModelBundle:
    ecosystem: str
    meta: dict
    feature_names: list[str]
    booster: xgb.Booster
    lock: threading.Lock


class MaintenanceModel:
    def __init__(self, model_dir: Path = MODEL_DIR):
        self.models: dict[str, ModelBundle] = {}
        self._load(model_dir / "maintenance_risk.json", model_dir / "metadata.json", "npm")
        maven_model = model_dir / "maintenance_risk_maven.json"
        maven_meta = model_dir / "metadata_maven.json"
        if maven_model.exists() and maven_meta.exists():
            self._load(maven_model, maven_meta, "maven")
        optional_profiles = [
            ("npm", "npm_release_only", "maintenance_risk_release_only.json", "metadata_release_only.json"),
            ("npm", "npm_github_basic", "maintenance_risk_npm_github.json", "metadata_npm_github.json"),
            ("maven", "maven_release_only", "maintenance_risk_maven_release_only.json", "metadata_maven_release_only.json"),
        ]
        for ecosystem, key, model_name, meta_name in optional_profiles:
            model_path, meta_path = model_dir / model_name, model_dir / meta_name
            if model_path.exists() and meta_path.exists():
                self._load(model_path, meta_path, ecosystem, model_key=key)
        self.default = self.models["npm"]

    def _load(self, model_path: Path, meta_path: Path, ecosystem: str, model_key: str | None = None):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        feature_names = meta["features"]
        if not set(feature_names).issubset(FEATURE_NAMES):
            raise RuntimeError(f"Le modèle {ecosystem} réclame des caractéristiques absentes du code.")
        booster = xgb.Booster()
        booster.load_model(str(model_path))
        if booster.feature_names and booster.feature_names != feature_names:
            raise RuntimeError(f"Les caractéristiques du booster {ecosystem} ne correspondent pas aux métadonnées.")
        self.models[model_key or ecosystem] = ModelBundle(ecosystem, meta, feature_names, booster, threading.Lock())

    @property
    def meta(self) -> dict:
        return self.default.meta

    @property
    def feature_names(self) -> list[str]:
        return self.default.feature_names

    @property
    def version(self) -> str:
        return self.default.meta["model_version"]

    def model_info(self) -> dict:
        return {name: {"model_version": bundle.meta["model_version"],
                       "trained_at": bundle.meta.get("trained_at"),
                       "trained_on": bundle.meta.get("trained_on"),
                       "test_macro_f1": bundle.meta.get("test_macro_f1"),
                       "dataset": bundle.meta.get("dataset"),
                       "features": bundle.feature_names}
                for name, bundle in self.models.items()}

    def predict(self, req: MaintenanceRiskRequest) -> MaintenanceRiskResponse:
        ecosystem = req.ecosystem.lower()
        selected = self.models.get(ecosystem)
        fallback = selected is None
        bundle = selected or self.default
        github_inputs = {
            "commits_12m": req.github_commits_12m,
            "days_since_last_commit": req.github_days_since_last_commit,
            "issues_opened_12m": req.github_issues_opened_12m,
            "issues_closed_12m": req.github_issues_closed_12m,
            "prs_merged_12m": req.github_prs_merged_12m,
            "release_pr_follow_rate_12m": req.github_release_pr_follow_rate_12m,
            "commits_recent_6m": req.github_commits_recent_6m,
            "commits_prior_6m": req.github_commits_prior_6m,
            "issues_opened_recent_6m": req.github_issues_opened_recent_6m,
            "issues_opened_prior_6m": req.github_issues_opened_prior_6m,
            "issues_closed_recent_6m": req.github_issues_closed_recent_6m,
            "issues_closed_prior_6m": req.github_issues_closed_prior_6m,
            "prs_merged_recent_6m": req.github_prs_merged_recent_6m,
            "prs_merged_prior_6m": req.github_prs_merged_prior_6m,
        }
        missing_github = any(name in bundle.feature_names and github_inputs.get(name) is None
                             for name in github_inputs)
        release_bundle = self.models.get(ecosystem + "_release_only")
        github_bundle = self.models.get(ecosystem + "_github_basic") if ecosystem == "npm" else None
        github_features_complete = bool(github_bundle) and all(
            github_inputs.get(name) is not None
            for name in github_bundle.feature_names if name in github_inputs
        ) and any(name in github_bundle.feature_names for name in github_inputs)
        used_github_profile = not fallback and missing_github and github_features_complete
        used_release_profile = not fallback and missing_github and not used_github_profile and release_bundle is not None
        if used_github_profile:
            bundle = github_bundle
        elif used_release_profile:
            bundle = release_bundle
        as_of = to_utc(req.as_of) if req.as_of else datetime.now(timezone.utc)
        releases = [(r.version, r.published_at) for r in req.releases]
        github_activity = {
            "commits_12m": req.github_commits_12m,
            "days_since_last_commit": req.github_days_since_last_commit,
            "issues_opened_12m": req.github_issues_opened_12m,
            "issues_closed_12m": req.github_issues_closed_12m,
            "prs_merged_12m": req.github_prs_merged_12m,
            "release_pr_follow_rate_12m": req.github_release_pr_follow_rate_12m,
            "commits_recent_6m": req.github_commits_recent_6m,
            "commits_prior_6m": req.github_commits_prior_6m,
            "issues_opened_recent_6m": req.github_issues_opened_recent_6m,
            "issues_opened_prior_6m": req.github_issues_opened_prior_6m,
            "issues_closed_recent_6m": req.github_issues_closed_recent_6m,
            "issues_closed_prior_6m": req.github_issues_closed_prior_6m,
            "prs_merged_recent_6m": req.github_prs_merged_recent_6m,
            "prs_merged_prior_6m": req.github_prs_merged_prior_6m,
        }
        feats = compute_features(releases, as_of, github_activity)
        if feats is None:
            raise NoReleaseError(f"{req.package} : aucune version publiée avant {as_of.isoformat()}")

        dm = xgb.DMatrix(np.array([feature_vector(feats, bundle.feature_names)], dtype=float),
                         feature_names=bundle.feature_names)
        with bundle.lock:
            proba = bundle.booster.predict(dm)[0]
            contrib = bundle.booster.predict(dm, pred_contribs=True)[0]
        probs = {LABELS[i]: float(proba[i]) for i in range(len(LABELS))}
        model_class = int(np.argmax(proba))
        contributions = contrib[model_class][:-1]
        order = np.argsort(-contributions)[:3]
        factors = []
        for index in order:
            name = bundle.feature_names[index]
            value = feats[name]
            factors.append(Factor(feature=name, label=FEATURE_LABELS[name],
                                  value=None if math.isnan(value) else round(float(value), 2),
                                  contribution=round(float(contributions[index]), 4)))

        level = LABELS[model_class]
        override = False
        if req.deprecated:
            level, override = "high", True
        warnings = []
        if fallback:
            warnings.append(f"No trained {req.ecosystem} model is installed; the npm model is used as an unvalidated fallback.")
        if bundle.ecosystem == "maven":
            warnings.append("Maven model: trained on a small sample and weakly validated; predictions are indicative only.")
        if used_release_profile:
            warnings.append("GitHub activity inputs are incomplete; using the release-history-only model profile.")
        elif used_github_profile:
            warnings.append("Release-to-merged-PR linkage is unavailable; using the GitHub-assisted model profile without that feature.")
        if len(req.releases) < 3:
            warnings.append("Moins de 3 versions connues : prédiction peu fiable.")
        if "commits_12m" in bundle.feature_names and (req.github_commits_12m is None or req.github_days_since_last_commit is None):
            warnings.append("Signaux GitHub de commits incomplets : les valeurs manquantes sont traitées comme manquantes.")
        if "issues_opened_12m" not in bundle.feature_names:
            warnings.append("Le modèle n'a pas été entraîné avec les caractéristiques historiques des issues GitHub.")
        elif req.github_issues_opened_12m is None or req.github_issues_closed_12m is None:
            warnings.append("Signaux GitHub d'issues incomplets : les valeurs manquantes sont traitées comme manquantes.")
        if "prs_merged_12m" not in bundle.feature_names:
            warnings.append("Le modèle n'a pas été entraîné avec le nombre historique de pull requests fusionnées.")
        elif req.github_prs_merged_12m is None:
            warnings.append("Le nombre de pull requests fusionnées est manquant : valeur inconnue.")
        if "release_pr_follow_rate_12m" not in bundle.feature_names:
            warnings.append("Le modèle n'a pas été entraîné avec le lien historique entre pull requests et publications.")
        elif req.github_release_pr_follow_rate_12m is None:
            warnings.append("Le taux historique de publications après PR fusionnée est manquant : valeur inconnue.")
        if override:
            warnings.append("Niveau 'high' imposé par le drapeau 'déprécié' ; les probabilités restent celles du modèle.")

        return MaintenanceRiskResponse(
            package=req.package, ecosystem=req.ecosystem, level=level, probabilities=probs,
            class_scores=probs, top_factors=factors, deprecated_override=override,
            model_version=bundle.meta["model_version"], warnings=warnings,
        )

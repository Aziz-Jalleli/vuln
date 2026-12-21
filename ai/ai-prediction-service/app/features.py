"""Caractéristiques du risque de maintenance.

Ce module est utilisé À LA FOIS par l'entraînement et par le service : une seule
définition des caractéristiques, pour qu'elles ne divergent jamais.

Règle anti-fuite : seules les versions publiées à la date `as_of` ou avant sont utilisées.

Les étiquettes (section finale) ne sont utilisées QUE par la construction du jeu de
données ; aucune colonne de résultat futur ne doit jamais figurer dans FEATURE_NAMES.
"""
from __future__ import annotations

import math
import re
import statistics
from datetime import datetime, timedelta, timezone
from typing import Iterable, Sequence

# (numéro de version, date de publication)
Release = tuple[str, datetime]

FEATURE_NAMES: list[str] = [
    "days_since_last_release",
    "days_since_last_stable_release",
    "releases_6m",
    "releases_12m",
    "releases_prev_12m",
    "releases_trend",
    "releases_total",
    "age_days",
    "mean_gap_days",
    "median_gap_days",
    "gap_cv",
    "major_versions",
    "prerelease_share_12m",
    "commits_12m",
    "days_since_last_commit",
    "issues_opened_12m",
    "issues_closed_12m",
    "prs_merged_12m",
    "release_pr_follow_rate_12m",
    "commits_recent_6m",
    "commits_prior_6m",
    "issues_opened_recent_6m",
    "issues_opened_prior_6m",
    "issues_closed_recent_6m",
    "issues_closed_prior_6m",
    "prs_merged_recent_6m",
    "prs_merged_prior_6m",
]

# Groupes nommés (remplacent le découpage positionnel FEATURE_NAMES[:13] etc.).
RELEASE_FEATURES: list[str] = [
    "days_since_last_release", "days_since_last_stable_release", "releases_6m",
    "releases_12m", "releases_prev_12m", "releases_trend", "releases_total",
    "age_days", "mean_gap_days", "median_gap_days", "gap_cv", "major_versions",
    "prerelease_share_12m",
]
GITHUB_BASIC_FEATURES: list[str] = [
    "commits_12m", "days_since_last_commit", "issues_opened_12m", "issues_closed_12m",
    "prs_merged_12m", "commits_recent_6m", "commits_prior_6m", "issues_opened_recent_6m",
    "issues_opened_prior_6m", "issues_closed_recent_6m", "issues_closed_prior_6m",
    "prs_merged_recent_6m", "prs_merged_prior_6m",
]
FEATURE_PROFILES: dict[str, list[str]] = {
    "release_only": RELEASE_FEATURES,
    "github_basic": RELEASE_FEATURES + GITHUB_BASIC_FEATURES,
    "full": FEATURE_NAMES,
}
assert set(FEATURE_PROFILES["full"]) == set(RELEASE_FEATURES) | set(GITHUB_BASIC_FEATURES) | {"release_pr_follow_rate_12m"}

# v2 only: richer release-history features. They live outside FEATURE_NAMES on purpose, so the v1 model, the v1
# dataset layout and every v1 test stay exactly as they were. Computed by compute_extra_features().
EXTRA_RELEASE_FEATURES: list[str] = [
    "releases_3m", "stable_releases_12m", "max_gap_days", "last_gap_days",
    "overdue_ratio", "last_gap_ratio", "releases_per_year",
]
assert not set(EXTRA_RELEASE_FEATURES) & set(FEATURE_NAMES)
FEATURE_PROFILES["release_plus"] = RELEASE_FEATURES + EXTRA_RELEASE_FEATURES

# Libellés lisibles pour l'explication (tableau de bord)
FEATURE_LABELS: dict[str, str] = {
    "days_since_last_release": "jours depuis la dernière version",
    "days_since_last_stable_release": "jours depuis la dernière version stable",
    "releases_6m": "versions publiées sur 6 mois",
    "releases_12m": "versions publiées sur 12 mois",
    "releases_prev_12m": "versions publiées entre 12 et 24 mois",
    "releases_trend": "évolution du rythme de publication (12 mois vs 12 mois précédents)",
    "releases_total": "nombre total de versions",
    "age_days": "âge du paquet (jours)",
    "mean_gap_days": "délai moyen entre deux versions (jours)",
    "median_gap_days": "délai médian entre deux versions (jours)",
    "gap_cv": "irrégularité des publications",
    "major_versions": "nombre de versions majeures",
    "prerelease_share_12m": "part de pré-versions sur 12 mois",
    "commits_12m": "commits du dépôt sur 12 mois",
    "days_since_last_commit": "jours depuis le dernier commit du dépôt",
    "issues_opened_12m": "issues ouvertes pendant les 12 mois précédents",
    "issues_closed_12m": "issues clôturées pendant les 12 mois précédents",
    "prs_merged_12m": "pull requests fusionnées pendant les 12 mois précédents",
    "release_pr_follow_rate_12m": "part des versions npm précédées d'une PR fusionnée dans les 30 jours",
    "commits_recent_6m": "commits GitHub pendant les 6 derniers mois",
    "commits_prior_6m": "commits GitHub pendant les 6 mois précédents",
    "issues_opened_recent_6m": "issues ouvertes pendant les 6 derniers mois",
    "issues_opened_prior_6m": "issues ouvertes pendant les 6 mois précédents",
    "issues_closed_recent_6m": "issues clôturées pendant les 6 derniers mois",
    "issues_closed_prior_6m": "issues clôturées pendant les 6 mois précédents",
    "prs_merged_recent_6m": "pull requests fusionnées pendant les 6 derniers mois",
    "prs_merged_prior_6m": "pull requests fusionnées pendant les 6 mois précédents",
}

NAN = float("nan")


def _optional_float(values: dict[str, float] | None, name: str) -> float:
    value = (values or {}).get(name)
    return NAN if value is None else float(value)


def to_utc(dt: datetime) -> datetime:
    """Datetime sensible au fuseau, en UTC (les dates naïves sont supposées UTC)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_iso(value: str) -> datetime:
    return to_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))


def _is_prerelease(version: str) -> bool:
    # semver : un suffixe "-xxx" (avant d'éventuelles métadonnées "+build") = pré-version
    return "-" in version.split("+", 1)[0]


_MAVEN_PRE_WORDS = {"alpha", "beta", "rc", "cr", "snapshot", "milestone", "preview", "dev", "nightly", "canary",
                    "incubating", "pre", "ea"}
_MAVEN_PRE_SHORT = {"a", "b", "m"}          # only with a number: a1, b2, M3


def is_prerelease(version: str, ecosystem: str = "npm") -> bool:
    """npm: semver '-suffix'. Maven has no semver: '-' also marks stable qualifiers ('33.0.0-jre'), so look for
    pre-release words (alpha, beta, rc, cr, M1, snapshot, ...) in the dot/dash separated tokens. 'Final', 'GA', 'RELEASE', 'jre',
    'android' and 'sp1' are stable."""
    if ecosystem.lower() != "maven":
        return _is_prerelease(version)
    for token in re.split(r"[.\-_+]", version.lower()):
        m = re.fullmatch(r"\d*([a-z]+)(\d*)", token)
        if m and (m.group(1) in _MAVEN_PRE_WORDS or (m.group(1) in _MAVEN_PRE_SHORT and m.group(2))):
            return True
    return False


def _major(version: str) -> str:
    return version.lstrip("vV").split(".", 1)[0].split("-", 1)[0]


def compute_features(releases: Iterable[Release], as_of: datetime,
                     github_activity: dict[str, float] | None = None, ecosystem: str = "npm") -> dict[str, float] | None:
    """Calcule les caractéristiques à la date `as_of`.

    Retourne None si le paquet n'a aucune version publiée à cette date.
    """
    as_of = to_utc(as_of)
    rel = sorted(((v, to_utc(d)) for v, d in releases if to_utc(d) <= as_of), key=lambda x: x[1])
    if not rel:
        return None

    def n_between(days_from: int, days_to: int) -> int:
        lo, hi = as_of - timedelta(days=days_to), as_of - timedelta(days=days_from)
        return sum(1 for _, d in rel if lo < d <= hi)

    last = rel[-1][1]
    stable = [d for v, d in rel if not is_prerelease(v, ecosystem)]

    gaps = [(b[1] - a[1]).total_seconds() / 86400 for a, b in zip(rel, rel[1:])]
    mean_gap = statistics.fmean(gaps) if gaps else NAN
    median_gap = statistics.median(gaps) if gaps else NAN
    gap_cv = (statistics.pstdev(gaps) / mean_gap) if len(gaps) >= 2 and mean_gap > 0 else NAN

    r12 = n_between(0, 365)
    r_prev = n_between(365, 730)
    in_12m = [v for v, d in rel if d > as_of - timedelta(days=365)]
    pre_share = (sum(is_prerelease(v, ecosystem) for v in in_12m) / len(in_12m)) if in_12m else NAN

    return {
        "days_since_last_release": (as_of - last).total_seconds() / 86400,
        "days_since_last_stable_release": ((as_of - stable[-1]).total_seconds() / 86400) if stable else NAN,
        "releases_6m": n_between(0, 183),
        "releases_12m": r12,
        "releases_prev_12m": r_prev,
        "releases_trend": r12 - r_prev,
        "releases_total": len(rel),
        "age_days": (as_of - rel[0][1]).total_seconds() / 86400,
        "mean_gap_days": mean_gap,
        "median_gap_days": median_gap,
        "gap_cv": gap_cv,
        "major_versions": len({_major(v) for v, _ in rel}),
        "prerelease_share_12m": pre_share,
        "commits_12m": _optional_float(github_activity, "commits_12m"),
        "days_since_last_commit": _optional_float(github_activity, "days_since_last_commit"),
        "issues_opened_12m": _optional_float(github_activity, "issues_opened_12m"),
        "issues_closed_12m": _optional_float(github_activity, "issues_closed_12m"),
        "prs_merged_12m": _optional_float(github_activity, "prs_merged_12m"),
        "release_pr_follow_rate_12m": _optional_float(github_activity, "release_pr_follow_rate_12m"),
        "commits_recent_6m": _optional_float(github_activity, "commits_recent_6m"),
        "commits_prior_6m": _optional_float(github_activity, "commits_prior_6m"),
        "issues_opened_recent_6m": _optional_float(github_activity, "issues_opened_recent_6m"),
        "issues_opened_prior_6m": _optional_float(github_activity, "issues_opened_prior_6m"),
        "issues_closed_recent_6m": _optional_float(github_activity, "issues_closed_recent_6m"),
        "issues_closed_prior_6m": _optional_float(github_activity, "issues_closed_prior_6m"),
        "prs_merged_recent_6m": _optional_float(github_activity, "prs_merged_recent_6m"),
        "prs_merged_prior_6m": _optional_float(github_activity, "prs_merged_prior_6m"),
    }


FEATURE_LABELS.update({
    "releases_3m": "versions publiées sur 3 mois",
    "stable_releases_12m": "versions stables publiées sur 12 mois",
    "max_gap_days": "plus long délai entre deux versions (jours)",
    "last_gap_days": "délai entre les deux dernières versions (jours)",
    "overdue_ratio": "retard actuel par rapport au rythme habituel (jours depuis la dernière version stable / délai médian)",
    "last_gap_ratio": "dernier délai par rapport au délai médian (ralentissement récent)",
    "releases_per_year": "versions par an depuis la première version",
})


def compute_extra_features(releases: Iterable[Release], as_of: datetime, ecosystem: str = "npm") -> dict[str, float]:
    """Additional release-history features for the `release_plus` profile. Same cut-off rule as compute_features:
    only releases published on or before `as_of`. Never infinite: ratios are NaN when the denominator is not > 0."""
    as_of = to_utc(as_of)
    rel = sorted(((v, to_utc(d)) for v, d in releases if to_utc(d) <= as_of), key=lambda x: x[1])
    if not rel:
        return {name: NAN for name in EXTRA_RELEASE_FEATURES}
    gaps = [(b[1] - a[1]).total_seconds() / 86400 for a, b in zip(rel, rel[1:])]
    median_gap = statistics.median(gaps) if gaps else NAN
    stable = [d for v, d in rel if not is_prerelease(v, ecosystem)]
    since_stable = ((as_of - stable[-1]).total_seconds() / 86400) if stable else NAN
    has_scale = gaps and median_gap > 0
    age_years = max((as_of - rel[0][1]).total_seconds() / 86400 / 365.0, 1.0)   # floor at 1 year: avoids inflated rates
    return {
        "releases_3m": sum(1 for _, d in rel if d > as_of - timedelta(days=91)),
        "stable_releases_12m": sum(1 for v, d in rel if d > as_of - timedelta(days=365) and not is_prerelease(v, ecosystem)),
        "max_gap_days": max(gaps) if gaps else NAN,
        "last_gap_days": gaps[-1] if gaps else NAN,
        "overdue_ratio": (since_stable / median_gap) if has_scale and since_stable == since_stable else NAN,
        "last_gap_ratio": (gaps[-1] / median_gap) if has_scale else NAN,
        "releases_per_year": len(rel) / age_years,
    }


def feature_vector(features: dict[str, float], names: Sequence[str] | None = None) -> list[float]:
    return [features[name] for name in (names or FEATURE_NAMES)]


# ---------------------------------------------------------------------------
# Étiquettes (entraînement uniquement) : ce qui se passe APRÈS la date T.
# ---------------------------------------------------------------------------
LABEL_WINDOW_DAYS = 365      # fenêtre d'observation après T

# ---- Politique v1 (conservée à l'identique pour reproduire l'ancien jeu de données) ----
LABELS = ["low", "medium", "high"]
SUSTAINED_COMMITS = 12       # environ un commit observé par mois
SUSTAINED_ISSUE_CLOSURES = 3 # résolution régulière d'issues


def label_outcome(releases: Sequence[Release], deprecated_in_window: bool, start: datetime, end: datetime,
                  future_commits: int | None = None, archived_in_window: bool = False,
                  future_issues_closed: int | None = None) -> str | None:
    """POLITIQUE v1 (obsolète, audit uniquement).

    low    : sustained published maintenance (2+ releases, or one release plus sustained commits/issues)
    medium : repository activity without a release, or one release without sustained repo activity
    high   : no releases, commits, or closed issues; or dated deprecation/archive transition
    """
    start, end = to_utc(start), to_utc(end)
    n = sum(1 for _, d in releases if start < to_utc(d) <= end)
    if deprecated_in_window or archived_in_window:
        return "high"
    if future_commits is None or future_issues_closed is None:
        return None
    commits = max(0, int(future_commits))
    closures = max(0, int(future_issues_closed))
    if n >= 2 or (n >= 1 and (commits >= SUSTAINED_COMMITS or closures >= SUSTAINED_ISSUE_CLOSURES)):
        return "low"
    if n == 0 and commits == 0 and closures == 0:
        return "high"
    if n >= 1 or commits > 0 or closures > 0:
        return "medium"
    return None


# ---- Politique v2 : continuation de la publication (source unique de vérité) ----
LABEL_POLICY_VERSION = "v2-release-continuation"
LABELS_V2 = ["continuing", "stalled", "dormant"]   # ordonnées : plus actif -> moins actif
LABEL_POLICY_V2_TEXT = (
    "Outcome observed in the 365 days after T (start < date <= end). "
    "y_release_stop = 1 when the package publishes NO stable (non-prerelease) release in the window; "
    "defined for every package with a release history, whether or not GitHub data exists. "
    "y_class (3 classes, thresholds are only '>= 1'): "
    "continuing = at least 1 stable release; "
    "stalled = no stable release but at least 1 prerelease or at least 1 default-branch commit; "
    "dormant = no release of any kind and 0 commits. "
    "y_class is null (row kept for the binary target) when the package has no complete future commit "
    "observation and no release in the window decides it. "
    "Deprecation/archive events are NOT part of the label (their dates are unknown); they are an audit field only. "
    "Maintenance activity is an observed-activity measure, not a safety or vulnerability score."
)


def label_outcome_v2(releases: Sequence[Release], start: datetime, end: datetime,
                     future_commits: int | None = None, ecosystem: str = "npm") -> dict:
    """Single source of truth for v2 outcomes. Used ONLY by dataset construction.

    Returned values are future outcomes: they must never be used as model inputs.
    """
    start, end = to_utc(start), to_utc(end)
    in_window = [v for v, d in releases if start < to_utc(d) <= end]
    n_any = len(in_window)
    n_stable = sum(1 for v in in_window if not is_prerelease(v, ecosystem))
    commits = None if future_commits is None else max(0, int(future_commits))
    if n_stable >= 1:
        cls = "continuing"
    elif n_any >= 1 or (commits is not None and commits >= 1):
        cls = "stalled"
    elif commits == 0:
        cls = "dormant"
    else:
        cls = None
    return {"n_stable_releases": n_stable, "n_releases_any": n_any,
            "future_commits": commits, "y_release_stop": int(n_stable == 0), "y_class": cls}


# Colonnes de résultat futur : jamais des caractéristiques.
OUTCOME_COLUMNS: list[str] = ["n_stable_releases", "n_releases_any", "future_commits",
                              "future_issues_closed", "y_release_stop", "y_class"]
assert not set(OUTCOME_COLUMNS) & set(FEATURE_NAMES)

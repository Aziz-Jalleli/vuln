# Maintenance target v2 (`v2-release-continuation`): policy, protocol, runbook

## What the model predicts
Observed maintenance activity of a package in the 365 days after a date T, from information available at T.
It is **not** a safety, vulnerability or quality score. `dormant` never means "unsafe".

## Label policy (single source: `app/features.py::label_outcome_v2`)
Window: `T < date <= T + 365d`.

| Target | Definition |
|---|---|
| `y_release_stop` (primary, binary) | 1 if no stable (non-prerelease) release in the window. Defined for every package with release history, with or without GitHub data. |
| `y_class` (3 classes) | `continuing` >= 1 stable release; `stalled` no stable release but >= 1 prerelease or >= 1 default-branch commit; `dormant` no release of any kind and 0 commits. Null if undecidable (no GitHub observation, no release). |

Only ">= 1" cut-offs are used (v1 used 12 commits / 3 closed issues, which had no documented basis).
Deprecation/archive events are **not** in the label: their dates are unknown (status snapshots are taken at
collection time), so they are kept as an audit field only. The code and the documentation share one text
constant (`LABEL_POLICY_V2_TEXT`).

## Known limitations (do not hide these from users)
1. The label is still a rule on future counts. Bots and monorepo commits inflate "commits" (`stalled`).
   A hand-labelled sample (~300 packages, stratified) is needed to validate that the labels match human judgement.
2. Packages sharing a repository have near-identical GitHub features and labels. All confidence intervals therefore
   resample whole repositories, and cohorts report "repository seen in training" vs "unseen".
3. The sample comes from `npm-high-impact` (popular today). Packages that were popular in 2023 and then died are
   under-represented, so base rates are biased. Results do not transfer to small packages.
4. The latest period (T=2025-11-27) was inspected in earlier experiments. It is a **diagnostic** holdout.
   The first clean holdout is T=2026-11-27, whose 12-month outcomes complete on 2027-11-27.
5. Maven has too few rows for a validated model; no Maven v2 model is produced.
6. Raw binary probabilities over-predict 'stop' in the mid range on the holdout (ECE ~0.04). `train_v2.py` now selects raw / Platt / isotonic by repository-grouped CV log-loss on validation only (a calibrator must beat raw by 0.002) and stores it in the model metadata; the calibrator is fitted on early-fit-model validation predictions and applied to the refit model, a small mismatch reported on the holdout.

## Evaluation protocol (fixed in `training/train_v2.py`)
Train on `early`, select on `validation` (3-class macro-F1; binary log-loss; 5 predefined candidates, no random search),
choose the binary threshold on validation (balanced accuracy), refit on early+validation, score the diagnostic holdout once.
Reports: macro-F1, per-class P/R/F1/support, confusion matrix, balanced accuracy, PR-AUC/ROC-AUC/Brier/log-loss (binary),
repository-cluster bootstrap CIs, baselines (rule, logistic regression), cohorts, and the three feature profiles
(`release_only` = exact current scan-time inputs, `github_basic`, `full`). No score target (e.g. 0.80) is used anywhere.

## Runbook (from the AI service directory, in order)
```bash
bash training/archive_v1.sh                                  # 1. back up v1 data, models, reports, features.py (never deletes)
python3 -m pytest tests -q                                   # 2. all tests must pass
python3 training/diagnose_labels.py                          # 3. read-only data diagnostics; keep the output
python3 training/build_dataset_v2.py                         # 4. data/v2/*.csv + dataset_info_v2.json (add --force only after archiving data/v2)
python3 training/train_v2.py                                 # 5. models/v2/*, reports/v2/metrics_v2.json, EVALUATION_V2.md
python3 training/verify_artifacts.py                         # 6. consistency check (exit code 1 on any problem)
```
`build_dataset_v2.py` reads local raw files only (no network, no `.env`) and refuses to overwrite a non-empty `data/v2`.
Raw-input hashes are stored in `dataset_info_v2.json`; `verify_artifacts.py` flags a changed raw file.

## What is NOT changed (on purpose)
- The serving API (`app/model.py`, `app/schemas.py`) and the v1 models still serve the old 3-class `low/medium/high`.
  Switching the API is a breaking change (labels, schemas, dashboard) and should follow review of `reports/v2`.
- v1 data, models and reports are untouched; v2 writes only to `data/v2`, `models/v2`, `reports/v2`.
- Old scripts (`train.py`, `train_scan_profiles.py`, `ablation.py`, `calibrate_class_margins.py`, `audit_training_labels.py`)
  still describe v1. Do not cite their numbers next to v2 results.

## Before exposing v2 to users
1. Review `reports/v2/EVALUATION_V2.md`, especially the unseen-repository and `github_features_absent` cohorts.
2. Hand-label ~300 packages and compare with `y_class`.
3. Re-evaluate on the T=2026-11-27 window when outcomes are complete (2027-11-27); only that result may be called a held-out result.
4. Then update `LABELS`, `Level`, `MaintenanceRiskResponse`, `model_info()` and the dashboard together, with a version bump.

## Experimental v2 endpoint (additive)
`POST /v2/release-stop` (main v2 route; `/v2/experimental/*` kept as a deprecated alias) (app/router_v2.py, wired with one line in app/main.py) serves the release-only binary model:
calibrated probability of no stable release in 12 months, `predicted_stop`, `active_at_as_of`, top factors, model/policy versions,
`evaluation_status`, and warnings (stop is not "unsafe"; little information for packages with no release in the prior 12 months).
npm only (Maven -> 422). Returns 503 when `models/v2` is missing. v1 endpoints, `/v1/train` and the v1 models are unchanged.
Do not present this as validated against human judgement until `reports/v2/human_labels` has been analysed.

## Calibration drift (observed)
On the diagnostic holdout the release-only model over-predicts 'stop' in the mid range (ECE 0.036; predicted 0.72 -> observed 0.64;
for active packages 0.718 -> 0.610), although validation selected raw probabilities. A validation-fitted calibrator did not help
(it worsened the full model). Operational rule: recalibrate on the newest completed 12-month window each year, track predicted vs
observed stop rate per probability bin, and present probabilities as approximate (the endpoint warns about this).

## Prerelease-only streams (checked on the diagnostic holdout)
943 of 8,783 active packages publish >=90% prereleases (nightly/preview streams); only 11.9% of them have no stable release in the next
12 months. For them 'stop' means 'no stable release', and the model is not measurably better than the simple rule (0.669 vs 0.675,
paired CI [-0.099, +0.089]). Excluding them leaves the active-package result unchanged (0.725 [0.699, 0.747] vs 0.720 for all active).
The endpoint warns when the prior-12-month prerelease share is >= 0.9.

## Batch endpoint

`POST /v2/release-stop/batch` accepts 1-500 items (same fields as `/release-stop`). Each item returns a result or its own `error`; one bad item never fails the batch (`failed` counts them). A missing model is a request-level 503.

## Freeze and pre-registered evaluation

1. `python training/freeze_v2.py` writes `models/v2/FROZEN.json` (SHA-256 of model, metadata, dataset info, code; threshold; protocol). It refuses to overwrite.
2. Do not retrain, re-threshold or re-calibrate the frozen model.
3. After 2027-11-27, re-collect data, build the datasets (`build_dataset_v2.py --out-dir data/v2_future`), then run `python training/evaluate_frozen.py --data-dir data/v2_future`. It refuses if hashes changed or the test period T is not 2026-11-27.
4. Primary criterion: lower 95% repository-cluster CI bound of (model - rule) macro-F1 on packages active at T is > 0. The result is reported mechanically as MET / NOT MET.

## v2 endpoint set (mirrors v1)

| v2 | Same role as v1 | Notes |
|---|---|---|
| `GET /health` | `/health` | also reports `v2_model_loaded` / `v2_model_version` |
| `GET /v2/model-info` | `/v1/model-info` | policy, features, threshold, calibration, frozen status, limitations |
| `GET /v2/model-evaluation` | `/v1/model-evaluation` | `metrics_v2.json` + any `frozen_evaluation_T*.json` |
| `POST /v2/maintenance-risk` | `/v1/maintenance-risk` | returns the v2 binary stop probability (same handler as `/v2/release-stop`) |
| `POST /v2/maintenance-risk/batch` | `/v1/maintenance-risk/batch` | 1-500 items, per-item errors |
| `POST /v2/risk-score` | `/v1/risk-score` | same scoring weights; accepts `maintenance_stop_probability`, mapped to low/medium/high with **placeholder cut-offs 0.35/0.65 (not validated)**; `maintenance_risk` still wins if given |
| `POST /v2/package-context` | `/v1/package-context` | deps.dev lookup, unchanged behaviour |
| `POST /v2/train`, `GET /v2/train/status` | `/v1/train*` | needs `TRAINING_API_KEY` + `ENABLE_V2_TRAINING=true`; refused (409) once `FROZEN.json` exists; trains into a staging dir and publishes only if the new model loads |

`/v2/experimental/{release-stop,release-stop/batch}` remain as a deprecated alias.

## v1 URLs answered by the v2 model (compatibility mode)

`POST /v1/maintenance-risk` and `/v1/maintenance-risk/batch` keep the v1 request and response shape, but **npm** requests are now computed by the v2 model. Maven requests still use the legacy v1 model.

- `level`: calibrated stop probability p -> low (<0.35), medium (<0.65), high. **Placeholder cut-offs, not validated.**
- `probabilities` / `class_scores`: low = 1-p, high = p, medium = 0 (v2 has no separate medium class; medium is a band).
- `deprecated: true` still forces `high` (`deprecated_override`).
- GitHub fields in the request are ignored.
- `warnings` holds only package-specific notes (inactive package, prereleases only, <3 releases, deprecated). The static caveats are not repeated per package because the scan service copies every warning into the scan report; they are in `/v2/model-info`.
- If the v2 model is not installed, the legacy v1 model answers and a warning says so. A request with no release before `as_of` still returns 422.
- Rollback: set `V1_USES_V2=false` in the service environment.
- `/v1/model-info` and `/v1/model-evaluation` still describe the legacy v1 model; `/v2/model-info` and `/v2/model-evaluation` describe what now serves npm.

## Maven (same protocol, separate model)

Same label policy and evaluation as npm, built from `maven_release_history.jsonl.gz` (+ `github_activity_maven`, `github_issues_maven`, status snapshots when present). Differences:

- **Pre-releases**: Maven has no semver, and `-` also marks stable qualifiers (`33.0.0-jre`). Pre-releases are recognised by qualifier words (alpha, beta, rc, cr, M1, snapshot, preview, dev, ea, incubating...). `Final`, `GA`, `RELEASE`, `jre`, `android`, `sp1` are stable.
- **Rows are not limited to artifacts with a GitHub repository** (v1 required it); the release-only model needs none. Artifacts keep the repository from the release history when known.
- **Correlation groups**: many artifacts of one project release together. Confidence intervals and calibration folds group by repository, else by Maven `groupId`, else by package.
- Models live in `models/v2_maven`, reports in `reports/v2_maven`; the npm files are untouched.

```powershell
.\.venv\Scripts\python.exe training\build_dataset_v2.py --ecosystem maven
.\.venv\Scripts\python.exe training\train_v2.py --data-dir data\v2_maven --models-dir models\v2_maven --reports-dir reports\v2_maven
```

Serving: `POST /v2/release-stop` with `"ecosystem": "Maven"` uses the Maven model (503 if not installed); `/v2/model-info?ecosystem=Maven` and `/v2/model-evaluation?ecosystem=Maven` describe it. The v1 URLs keep using the legacy v1 Maven model until you set `V1_MAVEN_USES_V2=true`, which should only happen after `reports/v2_maven/EVALUATION_V2.md` shows the model beats the simple rule on active artifacts with a confidence interval that excludes zero.


### Maven results (rebuilt on the recollected history, diagnostic holdout T=2025-11-27)

History recollected with `training/collect_maven_refresh.py` (version list from `maven-metadata.xml`, dates from the repository listing; 99.7% of dates agree within 2 days with the old search-index dates; 13 relocated coordinates dropped). The earlier Maven run was invalid: the search-index history lacked versions published after mid-2025, which produced a false 90% stop rate.

Stop rates by period: 43.7% / 46.4% / 49.1% (early / validation / holdout).

| Cohort (holdout) | Rows | Model macro-F1 | Rule | Model - rule 95% CI |
|---|---|---|---|---|
| all | 4077 | 0.858 | 0.862 | [-0.010, +0.004] |
| active at T | 2264 | 0.610 | 0.552 | [+0.016, +0.113] |
| active, excluding prerelease-heavy | 2207 | 0.572 | 0.457 | [+0.069, +0.166] |
| inactive at T | 1813 | 0.475 | 0.470 | [-0.001, +0.016] |
| active, prerelease-heavy (n=57) | 57 | 0.442 | 0.501 | [-0.268, +0.086] |

Reading: overall the model is no better than the simple rule; its advantage is limited to artifacts with a release in the last 12 months, and it meets the stated criterion (lower CI bound > 0 on active artifacts) on the diagnostic holdout only. On active artifacts mid-range probabilities under-estimate the stop rate (e.g. predicted 0.21, observed 0.42). GitHub features add nothing for the binary target. The 3-class target is not recommended: every holdout repository was already seen in training (only 10 unseen), and artifacts without GitHub data are 98% `continuing`.

## Reliability field and input hygiene (added)

`POST /v2/release-stop` (and the `/v2/maintenance-risk` aliases) now return `reliability` (`high` / `medium` / `low`) and
`reliability_reasons`. It is a transparent rule-based heuristic, **not a measured confidence**:

- `low`: fewer than 3 distinct releases; no release in the 12 months before `as_of`; no stable release in the known history;
  or almost all (>= 90%) recent releases are prereleases.
- `medium`: probability within 0.15 of the decision threshold; fewer than 6 releases; or package younger than one year.
- `high`: none of the above.

Duplicate version entries are counted once (earliest date kept) and reported in `warnings`. Input order does not matter.

## Freezing the Maven model

```
python training/freeze_v2.py --ecosystem maven
python training/evaluate_frozen.py --ecosystem maven --data-dir data/v2_maven_future   # only after the clean window exists
```
The freeze refuses a model or dataset of the wrong ecosystem; `GET /v2/model-info?ecosystem=Maven` shows the freeze once present.

## v2.1: richer features, prediction confidence, ranking measures

**Features.** New profile `release_plus` = the 13 `release_only` features + 7 release-history features
(`releases_3m`, `stable_releases_12m`, `max_gap_days`, `last_gap_days`, `overdue_ratio`, `last_gap_ratio`, `releases_per_year`),
computed by `compute_extra_features` with the same "only releases on or before as_of" rule. `release_only` stays the served
default. Whether `release_plus` replaces it is decided by `training/compare_profiles.py`, with a rule fixed in advance:
adopt only if the **validation** log-loss improves by >= 0.003 and macro-F1 does not drop by more than 0.005. The diagnostic
holdout is shown for information and never used to choose. Switch with `V2_SERVING_PROFILE=release_plus`.

**Confidence.** `app/confidence.py` implements split conformal prediction (target coverage 90%, thresholds fitted on the
validation period, separately for packages active/inactive at as_of). The API returns `prediction_set`
(`["stop"]`, `["continue"]` or both), `decision_confidence` (`confident` = one outcome left, `uncertain` = both) and
`confidence_detail` with the coverage and accuracy-when-confident actually measured on the diagnostic holdout.
It is not a guarantee under distribution shift; the holdout check is how we see whether it held on a later period.
`reliability` (v2.0) is a separate, rule-based heuristic (history length, activity, nearness to threshold).

**Measures.** `EVALUATION_V2.md` now also reports, on the diagnostic holdout: precision among the top 5/10/20% highest-risk
packages and lift over the base stop rate (all, active-at-T, and the simple rule for comparison), Brier skill versus always
predicting the base rate, and conformal coverage / share confident / accuracy when confident.

**Rerun** (rebuild is required: the dataset gets 7 new columns)
```
python training/build_dataset_v2.py --force
python training/train_v2.py --bootstrap 1000
python training/compare_profiles.py
```

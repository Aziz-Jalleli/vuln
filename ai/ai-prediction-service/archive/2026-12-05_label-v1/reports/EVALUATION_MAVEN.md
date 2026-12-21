# Maven maintenance model evaluation

This report evaluates Maven artifacts only. SBOM is a scan input format, not a separate ecosystem.

- Training: 845 snapshots across 265 upstream repositories.
- Future temporal test: 427 snapshots across 266 repositories.
- Repositories present in both periods: 265.
- Forward-time validation macro-F1 (early snapshot to later training snapshot): 0.802.

## Temporal test metrics

| Model | Macro-F1 | Accuracy | F1 low | F1 medium | F1 high |
|---|---:|---:|---:|---:|---:|
| Majority baseline | 0.026 | 0.040 | 0.077 | 0.000 | 0.000 |
| Release-gap rule | 0.328 | 0.269 | 0.098 | 0.258 | 0.627 |
| Logistic regression | 0.487 | 0.478 | 0.100 | 0.569 | 0.793 |
| XGBoost | 0.478 | 0.459 | 0.104 | 0.551 | 0.778 |

## Label definition

Labels describe observed maintenance during the following 12 months: low = sustained release activity; medium = some activity without sustained releases; high = no observed releases, commits, or issue closures, or a dated archive/deprecation transition. This is not a vulnerability or security-risk label.

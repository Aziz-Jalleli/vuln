# Maintenance prediction evaluation by ecosystem

The maintenance classifier estimates observed future maintenance activity. It does not predict vulnerabilities.
SBOM is an input format: predictions are evaluated for the npm or Maven components contained in the SBOM.

| Ecosystem | Training snapshots | Temporal test snapshots | Macro-F1 | Status |
|---|---:|---:|---:|---|
| npm | 29542 | 15703 | 0.745 | evaluated |
| Maven | 845 | 427 | 0.478 | evaluated |

## Per-class results

### npm

| Label | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| low | 0.940 | 0.769 | 0.845 | 7491 |
| medium | 0.564 | 0.627 | 0.594 | 3787 |
| high | 0.725 | 0.880 | 0.795 | 4425 |

### Maven

| Label | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| low | 0.056 | 0.706 | 0.104 | 17 |
| medium | 0.882 | 0.401 | 0.551 | 354 |
| high | 0.808 | 0.750 | 0.778 | 56 |

## Input coverage

- npm manifests and lockfiles: npm model and npm temporal evaluation.
- Maven POM files and CycloneDX SBOM Maven components: Maven model and Maven temporal evaluation.
- CycloneDX SBOM npm components: npm model and npm temporal evaluation.
- SBOM format does not have an independent model score; report by component ecosystem.
- Vulnerability matches come from OSV and are separate from maintenance-model labels.

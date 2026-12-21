"""Write one scope-aware summary for npm, Maven, and SBOM scan inputs."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORTS, DATA = ROOT / "reports", ROOT / "data"


def write_summary():
    npm_metrics_path = REPORTS / "metrics.json"
    maven_metrics_path = REPORTS / "metrics_maven.json"
    npm_info_path = DATA / "dataset_info.json"
    maven_info_path = DATA / "dataset_maven_info.json"
    npm = json.loads(npm_metrics_path.read_text(encoding="utf-8")) if npm_metrics_path.exists() else None
    maven = json.loads(maven_metrics_path.read_text(encoding="utf-8")) if maven_metrics_path.exists() else None
    npm_info = json.loads(npm_info_path.read_text(encoding="utf-8")) if npm_info_path.exists() else {}
    maven_info = json.loads(maven_info_path.read_text(encoding="utf-8")) if maven_info_path.exists() else {}

    rows = ["# Maintenance prediction evaluation by ecosystem", "",
            "The maintenance classifier estimates observed future maintenance activity. It does not predict vulnerabilities.",
            "SBOM is an input format: predictions are evaluated for the npm or Maven components contained in the SBOM.", "",
            "| Ecosystem | Training snapshots | Temporal test snapshots | Macro-F1 | Status |",
            "|---|---:|---:|---:|---|"]
    if npm:
        metric = npm["test_all"]["xgboost"]
        rows.append(f"| npm | {npm_info.get('n_train', 'n/a')} | {npm_info.get('n_test', 'n/a')} | "
                    f"{metric['macro_f1']:.3f} | evaluated |")
    else:
        rows.append("| npm | n/a | n/a | n/a | no evaluation report |")
    if maven:
        metric = maven["temporal_test"]["xgboost"]
        rows.append(f"| Maven | {maven_info.get('train_rows', 'n/a')} | {maven_info.get('test_rows', 'n/a')} | "
                    f"{metric['macro_f1']:.3f} | evaluated |")
    else:
        rows.append("| Maven | 0 | 0 | n/a | awaiting labeled Maven history and model training |")
    rows.extend(["", "## Per-class results", ""])
    for ecosystem, metrics in (("npm", npm), ("Maven", maven)):
        if not metrics:
            continue
        scored = metrics["test_all"]["xgboost"] if ecosystem == "npm" else metrics["temporal_test"]["xgboost"]
        rows.extend([f"### {ecosystem}", "", "| Label | Precision | Recall | F1 | Support |",
                     "|---|---:|---:|---:|---:|"])
        for label in ("low", "medium", "high"):
            item = scored["per_class"][label]
            rows.append(f"| {label} | {item['precision']:.3f} | {item['recall']:.3f} | "
                        f"{item['f1']:.3f} | {item['support']} |")
        rows.append("")
    rows.extend(["## Input coverage", "",
                 "- npm manifests and lockfiles: npm model and npm temporal evaluation.",
                 "- Maven POM files and CycloneDX SBOM Maven components: Maven model and Maven temporal evaluation.",
                 "- CycloneDX SBOM npm components: npm model and npm temporal evaluation.",
                 "- SBOM format does not have an independent model score; report by component ecosystem.",
                 "- Vulnerability matches come from OSV and are separate from maintenance-model labels.", ""])
    (REPORTS / "EVALUATION_ALL.md").write_text("\n".join(rows), encoding="utf-8")


if __name__ == "__main__":
    write_summary()

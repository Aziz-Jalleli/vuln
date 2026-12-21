# Service de prédiction IA

Service Python (FastAPI) du projet. Il fait deux choses :

1. **Classe l'activité de maintenance observée d'une dépendance** (`low`, `medium`, `high`) avec un modèle **XGBoost** entraîné sur un échantillon de paquets npm.
2. **Calcule un score de risque contextuel (0 à 100)** pour une vulnérabilité, par une somme pondérée à poids fixes (pas de ML).

## Démarrage

```bash
pip install -r requirements-dev.txt
python3 -m pytest -q                          # 29 tests
python3 -m uvicorn app.main:app --port 8000   # documentation interactive : http://localhost:8000/docs
```

Avec Docker (depuis la racine du dépôt) : `docker compose --profile ai up -d --build`

Avec le profil Compose `scan`, le service s'enregistre auprès d'Eureka sous `RISK-PREDICTION` et renouvelle son bail automatiquement. L'API Gateway peut alors le router par son identifiant de service, au lieu d'une adresse d'instance fixe.

## API

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/health` | État du service et version du modèle |
| GET | `/v1/model-info` | Caractéristiques, métriques de test, limites |
| POST | `/v1/maintenance-risk` | Risque de maintenance d'un paquet |
| POST | `/v1/maintenance-risk/batch` | Jusqu'à 500 paquets (un scan complet) |
| POST | `/v1/package-context` | Métadonnées de version via deps.dev |
| POST | `/v1/risk-score` | Score de risque contextuel d'une vulnérabilité |
| POST | `/v1/train` | Lance en arrière-plan un nouvel entraînement (clé `X-Training-Key` requise) |
| GET | `/v1/train/status` | État et métrique de test du dernier entraînement |

### Exemple : risque de maintenance

L'appelant (service Java) envoie la liste des versions avec leurs dates de publication.

```bash
curl -s localhost:8000/v1/maintenance-risk -H 'Content-Type: application/json' -d '{
  "ecosystem": "npm",
  "package": "exemple",
  "deprecated": false,
  "releases": [
    {"version": "1.0.0", "published_at": "2019-03-01T10:00:00Z"},
    {"version": "1.1.0", "published_at": "2020-06-15T10:00:00Z"},
    {"version": "1.2.0", "published_at": "2021-01-20T10:00:00Z"}
  ]
}'
```

Réponse (valeurs d'exemple) :

```json
{
  "package": "exemple", "ecosystem": "npm", "level": "high",
  "probabilities": {"low": 0.05, "medium": 0.06, "high": 0.89},
  "top_factors": [
    {"feature": "days_since_last_release", "label": "jours depuis la dernière version", "value": 2100.0, "contribution": 0.93}
  ],
  "deprecated_override": false, "model_version": "xgb-npm-2026-11-27-release-pr-links-v7", "warnings": []
}
```

- `top_factors` : les 3 caractéristiques qui poussent le plus vers le niveau prédit (valeurs SHAP natives de XGBoost), pour l'explication affichée dans le tableau de bord.
- `deprecated: true` impose `high` (état connu, pas une prédiction) ; `deprecated_override` l'indique et les probabilités restent celles du modèle.
- Le champ `warnings` signale les cas peu fiables (écosystème autre que npm, moins de 3 versions).

### Exemple : score de risque

```bash
curl -s localhost:8000/v1/risk-score -H 'Content-Type: application/json' -d '{
  "vulnerability_id": "GHSA-jfh8-c2jp-5v3q", "cvss": 10, "known_exploited": true,
  "scope": "production", "relation": "direct", "maintenance_risk": "low"}'
# => {"score": 92, "priority": "critical", "breakdown": {"severity": 35.0, "exploitability": 25.0, "exposure": 20.0, "dependency": 12.0}, ...}
```

| Composante | Poids | Calcul |
|---|---|---|
| Sévérité | 35 | 35 × CVSS / 10 |
| Exploitabilité | 25 | 25 × (1 si exploitation connue, sinon probabilité d'exploitation, sinon 0) |
| Exposition | 20 | 20 × (1 en production, 0,25 en développement ou test) |
| Importance de la dépendance | 20 | 12 × (1 direct, 0,6 transitif) + 8 × (0 low, 0,5 medium, 1 high) |

Priorité : ≥ 80 critical, ≥ 60 high, ≥ 40 medium, sinon low. **Ces poids sont des valeurs initiales choisies à la main**, à réviser avec l'équipe.

## Le modèle

**Caractéristiques** calculées avant la date d'évaluation : historique des versions, activité GitHub sur les 12 mois précédents et séparation récente/précédente sur deux fenêtres de 6 mois pour les commits, issues ouvertes/clôturées et PR fusionnées. Ces fenêtres permettent au modèle de voir si l'activité augmente ou baisse. La part des versions précédées d'une PR fusionnée est également fournie au modèle complet. Les signaux GitHub manquants restent manquants.

**Étiquette** (activité de maintenance observée pendant les 12 mois suivants) : `low` signifie maintenance publiée soutenue (2 versions ou plus, ou 1 version et au moins 12 commits ou 3 issues clôturées); `medium` signifie activité du dépôt sans nouvelle version, ou une version sans activité soutenue du dépôt; `high` signifie aucune version, commit ou issue clôturée, ou une transition datée vers déprécié/archivé. Ainsi, un dépôt très actif sans nouvelle version reste `medium`. Les seuils représentent une version tous les six mois, un commit par mois ou une issue close par trimestre. Les lignes sans observations futures complètes de commits et issues sont écartées. L'état actuel n'est jamais rétroactivement utilisé comme événement daté.

**Validation dans le temps** : entraînement avec T = 2024-11-27, test avec T = 2025-11-27 (futur jamais vu par le modèle).

| Modèle (test, étiquettes révisées) | F1 macro | IC 95 % |
|---|---|---|
| Classe majoritaire | 0,214 | [0,211 ; 0,217] |
| Règle simple (jours sans version) | 0,584 | [0,574 ; 0,593] |
| Régression logistique | 0,728 | [0,719 ; 0,737] |
| **XGBoost** | **0,743** | [0,733 ; 0,753] |

- La macro-F1 XGBoost actuelle est 0,743; son gain sur la régression logistique est de +0,008 à +0,021 (IC 95 % bootstrap).
- La classe `medium` reste la plus difficile, avec un F1 de 0,592.
- `high` ne veut pas dire « dangereux » : beaucoup de bibliothèques populaires sont terminées et stables.

Détails et matrice de confusion : [`reports/EVALUATION.md`](reports/EVALUATION.md). L'analyse de la classe `medium` est dans [`reports/LABEL_AUDIT.md`](reports/LABEL_AUDIT.md).

L'ablation avec les étiquettes révisées dans [`reports/FEATURE_ABLATION.md`](reports/FEATURE_ABLATION.md) montre que le lien entre PR fusionnées et versions améliore `medium` F1 de 0,579 à 0,588. Le gain macro-F1 est de 0,005, mais son IC 95 % [-0,0001 ; +0,0106] inclut zéro; l'amélioration n'est pas encore concluante.

## Limites connues

- **Modèles séparés par écosystème.** Le modèle npm existant reste dédié à npm. Un modèle Maven séparé doit être collecté, évalué et installé avant d'être utilisé; tant qu'il manque, l'API signale explicitement que son éventuel fallback npm est non validé.
- **SBOM est un format d'entrée, pas un écosystème.** Chaque composant extrait d'un SBOM est envoyé au modèle de son écosystème (npm ou Maven). Les rapports d'évaluation restent séparés par écosystème.
- **Signaux partiels** : commits/issues historiques disponibles pour la plupart des paquets; les transitions de statut ne sont observables qu'entre snapshots datés. Le nombre de contributeurs n'est pas collecté.
- **Paquets populaires uniquement** (liste `npm-high-impact`).
- Les snapshots actuels ne reconstruisent pas la date historique de dépréciation ou d'archivage avant le premier instantané.

## Reproduire l'entraînement

```bash
python3 training/collect_npm.py --n 3000   # écrit data/npm_release_history.jsonl.gz (reprise automatique)
python3 training/build_dataset.py          # data/dataset_{train,test}.csv
python3 training/train.py                  # ~75 s ; écrit models/ et reports/
```

Pour ajouter les signaux historiques de commits et d'issues, définir `GITHUB_TOKEN`, puis exécuter :

```bash
python3 training/collect_github_activity.py
python3 training/collect_github_issues.py  # inclut désormais le nombre de PR fusionnées par fenêtre
python3 training/collect_release_pr_links.py # relie chaque publication npm aux PR fusionnées avant elle
python3 training/build_dataset.py
python3 training/train.py
python3 training/ablation.py
```

Pour élargir l'échantillon npm déjà collecté sans refaire les requêtes réussies, exécuter `python3 training/collect_npm.py --n 17338`. La liste haute priorité contient 17 338 noms uniques; avec la graine par défaut, le collecteur ajoute les noms absents et réessaie les échecs. Il faut ensuite relancer les trois collecteurs GitHub, reconstruire le jeu, vérifier `data/data_quality.json`, puis entraîner. Cela ajoute des paquets distincts, pas seulement des instantanés supplémentaires.

Pour constituer un échantillon Maven plus large, le collecteur GitHub peut chercher jusqu'à 10 000 dépôts Java/Maven en combinant des plages de popularité et de dates de création, puis lire leurs POM racine et extraire les coordonnées déclarées. GitHub plafonne chaque requête de recherche à 1 000 résultats; les recherches sont espacées pour respecter les limites de l'API. Le résultat reste un échantillon de dépôts GitHub, pas un recensement complet de Maven Central. Ensuite, le collecteur de versions interroge Maven Central uniquement pour les coordonnées exactes issues des POM; il n'énumère pas le catalogue. Il sauvegarde par lots et s'arrête sur HTTP 403 ou 429. Ne pas relancer après un 403; attendre le rétablissement de l'accès ou contacter Sonatype si le blocage persiste. Il faut un `GITHUB_TOKEN` local pour découvrir les dépôts et collecter les historiques de commits/issues; ne jamais le mettre dans le dépôt ni le partager dans une conversation. Depuis PowerShell :

```powershell
$env:GITHUB_TOKEN = 'votre-token-local'
Set-Location ai/ai-prediction-service  # depuis la racine du dépôt
python training/collect_maven_candidates_github.py --max-repositories 10000 --max-coordinates 10000
python training/collect_maven.py --limit 500
python training/collect_github_activity.py --ecosystem maven --limit 500
python training/collect_github_issues.py --ecosystem maven --limit 500
python training/build_maven_dataset.py
python training/train_maven.py
```

La validation exige au moins 100 lignes d'entraînement, 50 lignes de test, cinq dépôts distincts et les trois classes dans les deux périodes. Les plis de validation sont groupés par dépôt source pour éviter que plusieurs artefacts du même dépôt se retrouvent de part et d'autre d'un pli. Le résultat s'enregistre séparément dans `models/maintenance_risk_maven.json`; le rapport est `reports/EVALUATION_MAVEN.md`. L'échantillon initial est ciblé sur des groupes Maven fréquents et ne représente pas encore tout Maven Central. Les lignes sans URL GitHub ni observations futures complètes sont exclues.

Les collecteurs incluent aussi un instantané historique supplémentaire (T = `t_train` − 12 mois), avec sa propre fenêtre de caractéristiques et d'étiquetage. Les collecteurs GitHub ont été étendus avec des comptes récents/précédents sur 6 mois. Pour rafraîchir ces signaux npm après avoir défini `GITHUB_TOKEN` localement :

```powershell
python training/collect_github_activity.py --ecosystem npm
python training/collect_github_issues.py --ecosystem npm
python training/collect_release_pr_links.py
python training/build_dataset.py
python training/train.py
python training/train_scan_profiles.py
```

Les anciens fichiers sont réinterrogés s'ils n'ont pas les champs `*_recent_6m` et `*_prior_6m`. Le collecteur d'activité préserve les historiques valides. Le collecteur d'issues remplace son fichier de sortie une fois toute la collecte terminée. Le jeu de test enregistré couvre les résultats jusqu'au `collected_at` courant; un nouveau holdout futur exige une fenêtre d'observation ultérieure complète.

`build_dataset.py` also writes `data/data_quality.json`. Review its `overall` status and check for npm fetch errors, invalid release dates, releases past the temporal cutoff, GitHub collection gaps, duplicate packages, repository disagreements, release-to-PR link feature coverage, missing features, and label imbalance before training.

Le collecteur d'issues enregistre aussi des snapshots datés d'état déprécié/archivé et le compte historique des PR fusionnées. `collect_release_pr_links.py` calcule la part des versions npm précédées par une PR fusionnée dans les 30 jours précédents. Les transitions de statut ne peuvent être étiquetées qu'entre deux snapshots; un statut actuel seul n'est pas traité comme événement historique. Les prédictions API acceptent `github_commits_12m`, `github_days_since_last_commit`, `github_issues_opened_12m`, `github_issues_closed_12m`, `github_prs_merged_12m`, `github_release_pr_follow_rate_12m` ainsi que les signaux `github_*_recent_6m` et `github_*_prior_6m`.

### Données OSV et deps.dev

Le rapport utilise OSV pour les vulnérabilités connues et deps.dev pour les métadonnées/graphe des dépendances. Pour collecter le contexte des versions npm les plus récentes présentes dans l'historique :

```bash
python3 training/collect_security_context.py --limit 100  # omettre --limit pour tout l'échantillon
```

Le résultat est `data/security_context.jsonl.gz` et contient les retours séparés des deux sources, y compris les erreurs par paquet. Il ne remplace pas le jeu d'entraînement du modèle de maintenance : les vulnérabilités connues aujourd'hui ne donnent pas une étiquette temporelle fiable de maintenance passée. Dans le flux de scan, les avis OSV sont récupérés par le service `veille-vulnerabilites`; ce collecteur sert à préparer/inspecter un corpus reproductible.

### Entraînement via HTTP

Définir un secret `TRAINING_API_KEY` dans l'environnement du service, puis appeler `POST /v1/train` avec l'en-tête `X-Training-Key`. Le service lance `training/train.py` sur les jeux train/test présents dans l'image, conserve l'ancien modèle pendant l'entraînement et ne charge le nouveau qu'après réussite. Consulter `GET /v1/train/status` pour l'état et le F1 macro mesuré sur le jeu de test temporel. Le endpoint est désactivé si le secret n'est pas configuré.

Le score actuel (F1 macro ≈ 0,75) est une amélioration mesurée sur le même test temporel. Un objectif de 0,90 ne peut pas être garanti par davantage d'entraînement; il faut continuer à enrichir les données et vérifier les métriques par classe sans fuite d'information.

La collecte lit `data/collection_meta.json` (date de collecte) : pour refaire une collecte à une nouvelle date, mettre ce fichier à jour avant de lancer `build_dataset.py`.

## Structure

```
app/            service (main, schemas, model, features, scoring)
training/       collecteurs npm/Maven, jeux de données, entraînement et rapports
data/           historiques et jeux train/test par écosystème
models/         modèles et métadonnées npm/Maven
reports/        rapports par écosystème et EVALUATION_ALL.md
tests/          29 tests, dont la parité entraînement / service
```

`app/features.py` est partagé par l'entraînement et le service : les caractéristiques ne peuvent pas diverger. Le test `test_train_serve_parity` le vérifie sur 25 paquets réels.

# Architecture de Vulnexus

## Périmètre et responsabilités

Ce document décrit le flux de scan actuel ainsi que les composants prévus pour le déploiement Kubernetes et la supervision. `analyse-depot` orchestre les appels REST synchrones; le scan lui-même s'exécute en arrière-plan et le client interroge son état.

| Composant | Responsabilité | Découverte ou dépendance externe |
|---|---|---|
| Frontend Angular | Téléverser les manifestes/SBOM, afficher les scans et les résultats | Appelle la passerelle API en HTTP |
| Ingress NGINX | Point d'entrée unique du cluster Minikube | Route les requêtes HTTP vers le frontend |
| Passerelle API | Exposer et router les API publiques | Découvre les services Spring via Eureka |
| `analyse-depot` | Extraire les dépendances, orchestrer les scans et enregistrer les résultats | PostgreSQL, `veille-vulnerabilites`, `risk-prediction` |
| `graphe-dependances` | Valider un graphe fourni, calculer la profondeur et classer les nœuds directs/transitifs | API interne exposée par la passerelle |
| `veille-vulnerabilites` | Interroger OSV pour une version exacte de paquet | API OSV |
| `risk-prediction` | Prédire le risque de maintenance, récupérer le contexte deps.dev et calculer le score de risque | API deps.dev |
| `remediation` *(prévu)* | Recommander des correctifs et composer le rapport final | Résultats du scan et avis de sécurité |
| PostgreSQL + pgvector | Conserver les scans et le corpus d'avis; permettre la recherche sémantique | Base partagée |
| Eureka | Enregistrer et découvrir les services | Registre interne |
| Prometheus / Grafana | Collecter les métriques, fournir tableaux de bord et alertes | Espace de supervision du cluster cible |

L'analyseur enregistre un scan, ses dépendances extraites et les résultats de vulnérabilité classés. Il demande les avis OSV à `veille-vulnerabilites`, puis transmet chaque avis à `risk-prediction` pour obtenir un score contextuel. Le service IA ne détecte pas les vulnérabilités : il fournit le contexte deps.dev et les prédictions de maintenance.

### Statut de `graphe-dependances`

`graphe-dependances` fournit maintenant une API qui reçoit des nœuds et des liens, vérifie les références, calcule la profondeur depuis le projet et indique quels paquets sont directs ou transitifs. Exemple : projet → `spring-boot-starter-web` → Tomcat; le starter est direct et Tomcat transitif. Le scanner n'envoie pas encore automatiquement les relations à cette API : pour le moment, le graphe doit être construit à partir des relations fournies par l'appelant. L'étape d'intégration suivante consiste à faire transmettre les relations CycloneDX; les POM seuls ne donnent pas l'arbre résolu des dépendances transitives.

## Diagramme des composants

```mermaid
flowchart TB
    Browser[Utilisateur / navigateur] -->|HTTP| Ingress[Ingress NGINX<br/>entrée Kubernetes]
    Ingress --> Front[Frontend Angular]
    Front -->|REST| Gateway[Passerelle API]

    Gateway -->|requêtes de scan| Analyse[1. Analyse du dépôt<br/>extraction et orchestration]
    Gateway -.->|découverte de services| Eureka[Serveur Eureka]
    Analyse -.->|découverte de services| Eureka
    Watch[3. Veille des vulnérabilités] -.-> Eureka
    AI[4. Prédiction du risque IA<br/>FastAPI] -.-> Eureka
    Gateway -->|requêtes de graphe| Graph[2. Graphe de dépendances<br/>API disponible]
    Graph -.-> Eureka
    Fix[5. Remédiation<br/>prévue] -.-> Eureka

    Analyse -->|paquet et version exacte| Watch
    Watch -->|requête| OSV[(API OSV)]
    Analyse -->|contexte paquet et scoring| AI
    AI -->|métadonnées de version| DepsDev[(API deps.dev)]
    Analyse --> DB[(PostgreSQL + pgvector<br/>scans, dépendances, résultats, avis)]
    Fix -.->|évolution éventuelle| Analyse

    Prom[Prometheus] -. collecte de métriques .-> Analyse
    Prom -. collecte de métriques .-> Watch
    Prom -. collecte de métriques .-> AI
    Prom -. collecte de métriques .-> Gateway
    Grafana[Tableaux de bord et alertes Grafana] --> Prom
```

Les flèches pleines représentent les appels ou échanges de données actifs; les flèches pointillées représentent la découverte, la supervision ou une intégration future. Eureka est un registre, pas un proxy de requêtes. OSV et deps.dev sont des sources externes. En Docker Compose local, le navigateur entre par la passerelle API; Ingress/Angular et Prometheus/Grafana représentent les composants de déploiement cible. L'API de `graphe-dependances` est active, mais l'analyseur ne l'alimente pas encore automatiquement. `remediation` reste prévu.

## Modèle entité-relation (ERD)

```mermaid
erDiagram
    SCANS ||--o{ SCAN_DEPENDENCIES : contient
    SCANS ||--o{ SCAN_VULNERABILITIES : rapporte
    SCAN_DEPENDENCIES ||--o{ SCAN_VULNERABILITIES : concerne

    SCANS {
        uuid id PK
        varchar project_name
        varchar filename
        varchar status
        varchar scope_name
        timestamptz created_at
        timestamptz completed_at
        text error_message
        text warnings_json
    }
    SCAN_DEPENDENCIES {
        bigint id PK
        uuid scan_id FK
        varchar ecosystem
        varchar package_name
        varchar version
        boolean direct
        varchar scope
        varchar purl
        varchar maintenance_risk
        text maintenance_risk_scores_json
        text package_context_json
    }
    SCAN_VULNERABILITIES {
        bigint id PK
        uuid scan_id FK
        bigint dependency_id FK
        varchar vulnerability_id
        integer risk_score
        varchar priority
        text vulnerability_json
        text risk_json
        text warning
    }
    ADVISORIES {
        text id PK
        text ecosystem
        text package
        text severity
        text summary
        text details
        timestamptz published
        vector_384 embedding
    }
```

`ADVISORIES` est le corpus OSV indépendant, utilisé par les fonctions de recherche sémantique et d'explication; les résultats du scan conservent le JSON exact des avis associés aux dépendances. `project_name` est actuellement un attribut de scan, pas une table `projects`. Le schéma de [db/init/001_init.sql](../db/init/001_init.sql) correspond aux entités JPA de `backend/services/analyse-depot`.

## Principales routes API

| Méthode | Route | Service | Fonction |
|---|---|---|---|
| `POST` | `/api/v1/scans` | Passerelle API → `analyse-depot` | Soumettre un manifeste ou un SBOM |
| `GET` | `/api/v1/scans/{scanId}` | Passerelle API → `analyse-depot` | Lire l'état du scan, les dépendances et les résultats |
| `POST` | `/api/dependency-graphs/v1/graphs` | Passerelle API → `graphe-dependances` | Construire un graphe et classer ses paquets par profondeur |
| `POST` | `/v1/vulnerabilities/query` | `veille-vulnerabilites` | Chercher les avis OSV selon le paquet, l'écosystème et sa version exacte |
| `POST` | `/v1/package-context` | `risk-prediction` | Récupérer le contexte paquet/version de deps.dev |
| `POST` | `/v1/risk-score` | `risk-prediction` | Calculer le score contextuel d'un avis |

## Initialisation locale de la base

Lors de la création initiale du volume PostgreSQL, Docker exécute `db/init/001_init.sql`, puis `db/init/002_seed.sql` dans l'ordre des noms de fichiers. Le script de seed ajoute un scan, une dépendance et un résultat synthétiques pour les démonstrations. Un volume PostgreSQL existant ne rejoue pas les scripts d'initialisation; il faut appliquer les fichiers SQL manuellement ou recréer un volume de développement jetable pour repartir de zéro.

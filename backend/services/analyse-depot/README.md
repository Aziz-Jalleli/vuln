# Analyse de dépôt

Service Spring Boot qui extrait les dépendances d'un manifeste, orchestre le scan et stocke scans, dépendances et résultats dans PostgreSQL.

## Structure

```text
src/main/java/tn/vulnexus/analyse_depot/
├── controller/
├── dto/
├── entity/
├── exception/
├── mapper/
├── repository/
└── service/
src/main/resources/application.yml
```

La configuration PostgreSQL, Eureka et l'URL du service IA sont définies dans `application.yml` et peuvent être remplacées par des variables d'environnement. Le service annonce `analyse-depot` à Eureka et utilise un `RestClient` avec Spring Cloud LoadBalancer pour découvrir `risk-prediction`. Aucun `application.properties` n'est utilisé.

## Démarrer

Depuis la racine du dépôt sous PowerShell :

```powershell
Copy-Item .env.example .env
docker compose --profile scan up --build
```

L'API Gateway est disponible sur `http://localhost:8085` (port 8080 à l'intérieur de Docker); le tableau Eureka est sur `http://localhost:8762` (port 8761 à l'intérieur de Docker). L'analyse directe est sur `http://localhost:8080` et l'API IA directe sur `http://localhost:8000`.

## API de scan

Le Gateway envoie `POST /api/v1/scans` vers l'analyseur. L'API accepte soit un upload `multipart/form-data` (champ fichier `file`, optionnellement `projectName` et `scope`), soit un objet JSON contenant le nom et le contenu :

```powershell
# Postman: Body > form-data; "file" doit être de type File.
# En PowerShell, l'API multipart peut aussi être appelée avec curl.exe:
curl.exe -X POST http://localhost:8085/api/v1/scans -F "file=@.\data\raw\samples\package-lock.json" -F "projectName=sample" -F "scope=production"
```

En accès direct JSON, `POST http://localhost:8080/v1/scans` prend :

```json
{
  "filename": "package-lock.json",
  "content": "<contenu du fichier>",
  "projectName": "mon-projet",
  "scope": "production"
}
```

La réponse `202 Accepted` contient `scanId`, `status` et `statusUrl`. Interroger `/api/v1/scans/{scanId}` via le Gateway ou `/v1/scans/{scanId}` directement pour lire l'état, les dépendances extraites, les vulnérabilités classées par score et les avertissements.

Le Gateway expose aussi les routes du modèle sous `/api/ai/**`, par exemple `GET http://localhost:8085/api/ai/v1/model-info`. Eureka découvre l'analyseur Spring Boot et l'API de prédiction Python; cette dernière s'enregistre et renouvelle son bail auprès d'Eureka au démarrage. Son tableau de bord local est exposé sur `http://localhost:8762` (port 8761 à l'intérieur de Docker).

Entrées acceptées :

- `pom.xml`: dépendances Maven déclarées directement lorsqu'elles ont une version explicite ou résolue depuis les propriétés locales. Les versions héritées d'un parent ou d'un BOM ne sont pas résolues par le scanner; dans ce cas, générez un SBOM CycloneDX (`mvn org.cyclonedx:cyclonedx-maven-plugin:makeAggregateBom`) et téléversez `target/bom.json`.
- `package-lock.json`: dépendances npm directes et transitives, lockfiles v1 à v3.
- `package.json`: dépendances déclarées directement uniquement.
- CycloneDX JSON: composants Maven/npm et relations direct/transitif lorsque le SBOM contient les références au composant racine.

L'orchestrateur appelle `veille-vulnerabilites` pour interroger OSV sur chaque version exacte. Le service IA fournit les métadonnées deps.dev, les prédictions de maintenance et les scores de risque contextuels. Les prédictions de maintenance ne sont demandées que pour npm, le modèle existant n'étant pas validé pour Maven. Pour ces prédictions, les dates de publication sont récupérées sur les registres npm/Maven. Les résultats sont persistés dans PostgreSQL et restent disponibles après le redémarrage du service.

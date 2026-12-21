# Veille des vulnérabilités

Service Spring Boot dédié aux recherches d'avis de sécurité auprès d'OSV. `analyse-depot` envoie l'écosystème, le nom et la version exacte d'un paquet; ce service interroge OSV et renvoie les avis trouvés. Le service IA reste responsable des métadonnées deps.dev et du score de risque.

## API interne

`POST /v1/vulnerabilities/query`

```json
{"ecosystem":"npm","package":"lodash","version":"4.17.20"}
```

La réponse contient `packageName`, `version`, `ecosystem`, `vulnerabilities` et `warnings`. En cas d'indisponibilité d'OSV, le service renvoie une liste vide accompagnée d'un avertissement. Il s'enregistre auprès d'Eureka sous `veille-vulnerabilites`.

Lancer toute la pile avec `docker compose --profile scan up --build` depuis la racine du dépôt.

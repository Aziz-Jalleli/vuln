# Service de graphe des dépendances

Service Spring Boot qui reçoit les nœuds et les liens d'un graphe de dépendances, vérifie les références, calcule la profondeur depuis le projet et classe les paquets comme directs ou transitifs.

## API

`POST /v1/graphs`

Accès via la passerelle : `POST http://localhost:8085/api/dependency-graphs/v1/graphs`.
Accès direct depuis l'hôte : `POST http://localhost:8084/v1/graphs`.

```json
{
  "projectName": "demo-maven-app",
  "rootId": "project",
  "nodes": [
    {"id":"project","name":"demo-maven-app","type":"project"},
    {"id":"web","name":"spring-boot-starter-web","version":"3.4.4","ecosystem":"Maven","type":"dependency"},
    {"id":"tomcat","name":"spring-boot-starter-tomcat","version":"3.4.4","ecosystem":"Maven","type":"dependency"},
    {"id":"lombok","name":"lombok","version":"1.18.36","ecosystem":"Maven","type":"dependency"}
  ],
  "edges": [
    {"from":"project","to":"web"},
    {"from":"web","to":"tomcat"},
    {"from":"project","to":"lombok"}
  ]
}
```

La réponse renvoie les nœuds et liens ainsi que `relation` (`root`, `direct`, `transitive` ou `unreachable`) et `depth`. Une arête va du paquet parent vers le paquet dont il dépend. Pour ce graphe, `spring-boot-starter-web` et Lombok sont directs; Tomcat est transitif car il est atteint via le starter Web.

Contrôle de santé : `GET http://localhost:8084/v1/graphs/health` depuis l'hôte.

Lancer le service avec `docker compose --profile scan up --build graphe-dependances`. Le service s'enregistre auprès d'Eureka sous `graphe-dependances`.

## Limite d'intégration actuelle

L'API construit le graphe à partir des nœuds et des liens fournis par l'appelant. Le scanner n'envoie pas encore automatiquement les relations extraites. Les SBOM CycloneDX incluent des relations exploitables; l'extracteur doit les transmettre pour que le graphe soit construit directement à partir d'un scan. Les POM Maven seuls ne contiennent généralement pas l'arbre résolu des dépendances transitives.

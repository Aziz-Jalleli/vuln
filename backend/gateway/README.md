# API Gateway

Spring Cloud Gateway is the public entry point for Vulnexus services. It discovers service instances through Eureka and uses Spring Cloud LoadBalancer for routing.

## Routes

- `http://localhost:8085/api/v1/scans` routes to the `analyse-depot` service.
- `http://localhost:8085/api/ai/v1/**` routes to `risk-prediction` (for example, `/api/ai/v1/model-info`).
- The Eureka registry/dashboard is available at `http://localhost:8762` (container port 8761).

Start all services from the repository root with `docker compose --profile scan up --build`. Services remain directly reachable on ports 8080 (analyzer) and 8000 (prediction) for local troubleshooting.

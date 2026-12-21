# Eureka Server

Service registry for the API Gateway, Spring Boot analyzer, and Python risk-prediction API. Spring services register through Spring Cloud Netflix Eureka; the Python service registers and sends lease heartbeats through the Eureka REST API.

The local registry/dashboard is available at `http://localhost:8762` (the container still listens on port 8761). It is started with `docker compose --profile scan up --build` from the repository root.

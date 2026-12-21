# syntax=docker/dockerfile:1.7
FROM maven:3.9.9-eclipse-temurin-21 AS build
WORKDIR /workspace
COPY pom.xml .
RUN --mount=type=cache,id=vulnexus-maven-repository,target=/root/.m2/repository,sharing=locked \
    mvn -B -U dependency:go-offline
COPY src ./src
RUN --mount=type=cache,id=vulnexus-maven-repository,target=/root/.m2/repository,sharing=locked \
    mvn -B -DskipTests package

FROM eclipse-temurin:21-jre
WORKDIR /app
RUN useradd --system --uid 10002 appuser
COPY --from=build /workspace/target/auth-service-0.1.0.jar /app/app.jar
USER appuser
EXPOSE 8090
ENTRYPOINT ["java", "-jar", "/app/app.jar"]

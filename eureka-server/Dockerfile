# syntax=docker/dockerfile:1.7
FROM maven:3.9.9-eclipse-temurin-21 AS build
WORKDIR /workspace
COPY pom.xml .
COPY src ./src
RUN --mount=type=cache,id=vulnexus-maven-repository,target=/root/.m2/repository,sharing=locked \
    for attempt in 1 2 3; do \
      mvn -B -U -DskipTests package && exit 0; \
      if [ "$attempt" -eq 3 ]; then exit 1; fi; \
      sleep $((attempt * 5)); \
    done; \
    exit 1

FROM eclipse-temurin:21-jre
WORKDIR /app
RUN useradd --system --uid 10003 appuser
COPY --from=build /workspace/target/eureka-server-0.1.0.jar /app/app.jar
USER appuser
EXPOSE 8761
ENTRYPOINT ["java", "-jar", "/app/app.jar"]

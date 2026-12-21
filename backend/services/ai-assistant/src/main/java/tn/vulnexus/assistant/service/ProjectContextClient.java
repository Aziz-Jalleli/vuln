package tn.vulnexus.assistant.service;

import com.fasterxml.jackson.databind.JsonNode;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpHeaders;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;

import java.util.UUID;

/** Calls the analysis service through the gateway, which revalidates the user's JWT and project permission. */
@Component
public class ProjectContextClient {
    private final RestClient http;

    public ProjectContextClient(RestClient.Builder builder,
                                @Value("${vulnexus.gateway.base-url:http://api-gateway:8080}") String gatewayUrl) {
        this.http = builder.baseUrl(gatewayUrl).build();
    }

    public JsonNode get(UUID projectId, String authorization) {
        try {
            return http.get().uri("/api/v1/projects/{id}/assistant-context", projectId)
                    .header(HttpHeaders.AUTHORIZATION, authorization)
                    .retrieve().body(JsonNode.class);
        } catch (RestClientResponseException exception) {
            throw new ProjectAccessException(exception.getStatusCode().value());
        } catch (RestClientException exception) {
            throw new ProjectContextUnavailableException();
        }
    }

    public static final class ProjectAccessException extends RuntimeException {
        private final int status;
        public ProjectAccessException(int status) { super("Project is unavailable or you do not have permission to view it."); this.status = status; }
        public int status() { return status; }
    }

    public static final class ProjectContextUnavailableException extends RuntimeException {
        public ProjectContextUnavailableException() { super("The project analysis service is unavailable. Try again shortly."); }
    }
}

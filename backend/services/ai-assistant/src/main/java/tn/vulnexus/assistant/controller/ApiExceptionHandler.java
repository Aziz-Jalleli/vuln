package tn.vulnexus.assistant.controller;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.client.ResourceAccessException;
import tn.vulnexus.assistant.service.RagService;
import tn.vulnexus.assistant.service.ProjectContextClient;

import java.time.Instant;
import java.util.Map;

@RestControllerAdvice
public class ApiExceptionHandler {
    @ExceptionHandler(RagService.KnowledgeBaseEmptyException.class)
    ResponseEntity<Map<String, Object>> emptyKnowledgeBase() {
        return error(HttpStatus.NOT_FOUND, "No evidence is available for this account or the selected project yet.");
    }

    @ExceptionHandler({ResourceAccessException.class})
    ResponseEntity<Map<String, Object>> ollamaUnavailable() {
        return error(HttpStatus.SERVICE_UNAVAILABLE, "Ollama is unavailable. Start the Ollama container and verify the configured URL and model names.");
    }
    @ExceptionHandler(ProjectContextClient.ProjectAccessException.class)
    ResponseEntity<Map<String, Object>> projectAccess(ProjectContextClient.ProjectAccessException exception) {
        HttpStatus status = exception.status() == 401 ? HttpStatus.UNAUTHORIZED
                : exception.status() == 403 ? HttpStatus.FORBIDDEN
                : exception.status() == 404 ? HttpStatus.NOT_FOUND : HttpStatus.BAD_GATEWAY;
        return error(status, exception.getMessage());
    }
    @ExceptionHandler(ProjectContextClient.ProjectContextUnavailableException.class)
    ResponseEntity<Map<String, Object>> projectServiceUnavailable(ProjectContextClient.ProjectContextUnavailableException exception) {
        return error(HttpStatus.SERVICE_UNAVAILABLE, exception.getMessage());
    }

    @ExceptionHandler(IllegalStateException.class)
    ResponseEntity<Map<String, Object>> invalidModelResponse(IllegalStateException exception) {
        return error(HttpStatus.BAD_GATEWAY, exception.getMessage());
    }
    @ExceptionHandler(org.springframework.web.client.RestClientResponseException.class)
    ResponseEntity<Map<String, Object>> ollamaRejected(org.springframework.web.client.RestClientResponseException e) {
        return error(HttpStatus.BAD_GATEWAY, "Ollama rejected the request (" + e.getStatusCode().value()
                + "). Check that the chat and embedding models are pulled.");
    }

    private ResponseEntity<Map<String, Object>> error(HttpStatus status, String message) {
        return ResponseEntity.status(status).body(Map.of("status", status.value(), "error", message, "timestamp", Instant.now().toString()));
    }
}

package tn.vulnexus.assistant.controller;

import jakarta.validation.Valid;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import tn.vulnexus.assistant.dto.AssistantDtos;
import tn.vulnexus.assistant.service.RagService;

import java.util.Arrays;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;

@RestController
@RequestMapping("/v1")
public class AssistantController {
    private final RagService rag;

    public AssistantController(RagService rag) { this.rag = rag; }

    @PostMapping("/knowledge")
    @ResponseStatus(HttpStatus.CREATED)
    public AssistantDtos.IngestResponse ingest(@Valid @RequestBody AssistantDtos.IngestRequest request,
            @RequestHeader("X-User-Id") UUID userId,
            @RequestHeader(value = "X-User-Permissions", required = false) String rawPermissions,
            @RequestHeader(HttpHeaders.AUTHORIZATION) String authorization) {
        return rag.ingest(request, userId, permissions(rawPermissions), authorization);
    }

    @PostMapping("/ask")
    public AssistantDtos.AskResponse ask(@Valid @RequestBody AssistantDtos.AskRequest request,
            @RequestHeader("X-User-Id") UUID userId,
            @RequestHeader(HttpHeaders.AUTHORIZATION) String authorization) {
        return rag.ask(request, userId, authorization);
    }

    private Set<String> permissions(String raw) {
        return raw == null || raw.isBlank() ? Set.of()
                : Arrays.stream(raw.split(",")).map(String::trim).filter(s -> !s.isEmpty()).collect(Collectors.toUnmodifiableSet());
    }
}

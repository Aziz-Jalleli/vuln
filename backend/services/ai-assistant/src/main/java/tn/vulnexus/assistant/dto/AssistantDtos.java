package tn.vulnexus.assistant.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

import java.util.List;
import java.util.UUID;

public final class AssistantDtos {
    private AssistantDtos() { }

    public record IngestRequest(
            @NotBlank @Size(max = 200) String sourceId,
            @NotBlank @Size(max = 300) String title,
            @NotBlank @Size(max = 100_000) String content,
            UUID projectId,
            boolean shared) { }

    public record IngestResponse(String sourceId, int chunksStored) { }

    public record AskRequest(@NotBlank @Size(max = 2_000) String question, Integer topK, UUID projectId) { }

    public record Source(String sourceId, String title, String excerpt, double similarity, String scope) { }

    public record AskResponse(String answer, String model, List<Source> sources) { }
}

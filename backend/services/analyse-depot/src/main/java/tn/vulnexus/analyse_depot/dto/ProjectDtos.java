package tn.vulnexus.analyse_depot.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

import java.time.Instant;
import java.util.UUID;

public final class ProjectDtos {
    private ProjectDtos() { }

    public record CreateProjectRequest(@NotBlank @Size(max = 120) String name, @Size(max = 500) String description) { }
    public record UpdateProjectRequest(@NotBlank @Size(max = 120) String name, @Size(max = 500) String description) { }

    public record ProjectResponse(UUID id, UUID ownerId, String name, String description, Instant createdAt) { }

    public record ScanListItem(UUID scanId, String filename, String status, Instant createdAt, Instant completedAt) { }
}

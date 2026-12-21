package tn.vulnexus.analyse_depot.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.util.UUID;

public record ScanRequest(
        @NotBlank @Size(max = 255) String filename,
        @NotBlank @Size(max = 2_000_000) String content,
        @Size(max = 200) String projectName,
        @Pattern(regexp = "production|development") String scope,
        UUID projectId
) {
    /** Keeps the previous 4-argument form working. */
    public ScanRequest(String filename, String content, String projectName, String scope) {
        this(filename, content, projectName, scope, null);
    }

    public String normalizedScope() {
        return scope == null || scope.isBlank() ? "production" : scope;
    }
}

package tn.vulnexus.analyse_depot.dto;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

public record ScanResponse(
        UUID scanId,
        UUID ownerId,
        String projectName,
        String filename,
        String status,
        Instant createdAt,
        Instant completedAt,
        String error,
        List<String> warnings,
        List<DependencyResponse> dependencies,
        List<VulnerabilityResponse> vulnerabilities,
        ScanSummary summary
) {
    public record ScanSummary(int dependencies, int directDependencies, int vulnerabilities, int scoredVulnerabilities) {}
}

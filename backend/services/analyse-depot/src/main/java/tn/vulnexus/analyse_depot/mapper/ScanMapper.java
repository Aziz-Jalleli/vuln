package tn.vulnexus.analyse_depot.mapper;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Component;
import tn.vulnexus.analyse_depot.dto.DependencyResponse;
import tn.vulnexus.analyse_depot.dto.ScanResponse;
import tn.vulnexus.analyse_depot.dto.VulnerabilityResponse;
import tn.vulnexus.analyse_depot.entity.DependencyEntity;
import tn.vulnexus.analyse_depot.entity.ScanEntity;
import tn.vulnexus.analyse_depot.entity.VulnerabilityEntity;

import java.util.List;

@Component
public class ScanMapper {
    private final ObjectMapper objectMapper;

    public ScanMapper(ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
    }

    public ScanResponse toResponse(ScanEntity scan, List<DependencyEntity> dependencies,
                                   List<VulnerabilityEntity> vulnerabilities) {
        List<DependencyResponse> dependencyResponses = dependencies.stream().map(dependency ->
                new DependencyResponse(dependency.getId(), dependency.getEcosystem(), dependency.getPackageName(),
                        dependency.getVersion(), dependency.isDirect(), dependency.getScope(), dependency.getPurl(),
                        dependency.getMaintenanceRisk(), readTree(dependency.getMaintenanceRiskScoresJson()),
                        readTree(dependency.getPackageContextJson()), dependency.getParentKey())).toList();
        List<VulnerabilityResponse> vulnerabilityResponses = vulnerabilities.stream().map(vulnerability ->
                new VulnerabilityResponse(vulnerability.getId(), vulnerability.getDependency().getId(),
                        vulnerability.getVulnerabilityId(), vulnerability.getScore(), vulnerability.getPriority(),
                        readTree(vulnerability.getVulnerabilityJson()), readTree(vulnerability.getRiskJson()),
                        vulnerability.getWarning())).toList();
        int scored = (int) vulnerabilities.stream().filter(item -> item.getScore() != null).count();
        ScanResponse.ScanSummary summary = new ScanResponse.ScanSummary(dependencies.size(),
                (int) dependencies.stream().filter(DependencyEntity::isDirect).count(), vulnerabilities.size(), scored);
        return new ScanResponse(scan.getId(), scan.getOwnerId(), scan.getProjectName(), scan.getFilename(), scan.getStatus().name(),
                scan.getCreatedAt(), scan.getCompletedAt(), scan.getErrorMessage(), readWarnings(scan.getWarningsJson()),
                dependencyResponses, vulnerabilityResponses, summary);
    }

    private JsonNode readTree(String json) {
        if (json == null || json.isBlank()) return null;
        try {
            return objectMapper.readTree(json);
        } catch (Exception ignored) {
            return objectMapper.getNodeFactory().textNode(json);
        }
    }

    private List<String> readWarnings(String json) {
        try {
            return objectMapper.readValue(json, new TypeReference<>() {});
        } catch (Exception ignored) {
            return List.of();
        }
    }
}

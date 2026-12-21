package tn.vulnexus.analyse_depot.dto;

import com.fasterxml.jackson.databind.JsonNode;

public record DependencyResponse(
        Long id,
        String ecosystem,
        String packageName,
        String version,
        boolean direct,
        String scope,
        String purl,
        String maintenanceRisk,
        JsonNode maintenanceRiskScores,
        JsonNode packageContext,
        String parentKey
) {}

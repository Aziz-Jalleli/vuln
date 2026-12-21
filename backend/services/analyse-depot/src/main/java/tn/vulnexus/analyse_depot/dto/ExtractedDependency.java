package tn.vulnexus.analyse_depot.dto;

public record ExtractedDependency(
        String ecosystem,
        String packageName,
        String version,
        boolean direct,
        String scope,
        String purl,
        String parentKey
) {}

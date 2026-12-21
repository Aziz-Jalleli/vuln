package tn.vulnexus.analyse_depot.dto;

import java.util.List;

public record ExtractionResult(List<ExtractedDependency> dependencies, List<String> warnings) {}

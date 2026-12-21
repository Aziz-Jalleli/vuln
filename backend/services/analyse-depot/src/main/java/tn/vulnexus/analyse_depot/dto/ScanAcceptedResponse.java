package tn.vulnexus.analyse_depot.dto;

import java.util.UUID;

public record ScanAcceptedResponse(UUID scanId, String status, String statusUrl) {}

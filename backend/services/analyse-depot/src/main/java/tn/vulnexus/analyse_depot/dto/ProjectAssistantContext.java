package tn.vulnexus.analyse_depot.dto;

import java.util.List;
import java.util.UUID;

/** Minimal, owner-authorized project evidence returned for an assistant request. */
public record ProjectAssistantContext(UUID projectId, UUID ownerId, String projectName, String description,
                                       List<ScanResponse> scans) { }

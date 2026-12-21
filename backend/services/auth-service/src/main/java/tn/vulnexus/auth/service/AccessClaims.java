package tn.vulnexus.auth.service;

import java.time.Instant;
import java.util.List;
import java.util.Set;
import java.util.UUID;

public record AccessClaims(UUID userId, String email, List<String> roles, Set<String> permissions, Instant issuedAt) { }

package tn.vulnexus.analyse_depot.security;

import jakarta.servlet.http.HttpServletRequest;

import java.util.Set;
import java.util.UUID;

/** The caller, as verified by the api-gateway and forwarded in X-User-Id / X-User-Permissions. */
public record CurrentUser(UUID id, Set<String> permissions) {
    public static final String ATTRIBUTE = "vulnexus.currentUser";

    public boolean can(String permission) { return permissions.contains(permission); }

    public static CurrentUser of(HttpServletRequest request) {
        Object value = request.getAttribute(ATTRIBUTE);
        if (value instanceof CurrentUser user) return user;
        throw new IllegalStateException("No authenticated user on this request: GatewayIdentityFilter did not run.");
    }
}

package tn.vulnexus.analyse_depot.security;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;

/**
 * Every /v1/** request must carry the identity the gateway verified. The gateway deletes any X-User-* headers sent by
 * the client before setting its own, and this service's port is not published, so the headers can be trusted.
 * A request without a valid X-User-Id gets 401 here, before any controller runs.
 */
@Component
public class GatewayIdentityFilter extends OncePerRequestFilter {
    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return !request.getRequestURI().startsWith("/v1/");
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        UUID id = null;
        try {
            String header = request.getHeader("X-User-Id");
            if (header != null) id = UUID.fromString(header.trim());
        } catch (IllegalArgumentException ignored) {
            // falls through to 401
        }
        if (id == null) {
            response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
            response.setContentType("application/json");
            response.getOutputStream().write("{\"error\":\"UNAUTHENTICATED\",\"message\":\"Sign in through the gateway.\"}"
                    .getBytes(StandardCharsets.UTF_8));
            return;
        }
        String raw = request.getHeader("X-User-Permissions");
        Set<String> permissions = raw == null || raw.isBlank() ? Set.of()
                : Arrays.stream(raw.split(",")).map(String::trim).filter(s -> !s.isEmpty()).collect(Collectors.toUnmodifiableSet());
        request.setAttribute(CurrentUser.ATTRIBUTE, new CurrentUser(id, permissions));
        chain.doFilter(request, response);
    }
}

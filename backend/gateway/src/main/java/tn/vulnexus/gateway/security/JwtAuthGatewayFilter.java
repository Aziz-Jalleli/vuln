package tn.vulnexus.gateway.security;

import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.crypto.MACVerifier;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;
import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.cloud.gateway.filter.GlobalFilter;
import org.springframework.core.Ordered;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.server.reactive.ServerHttpRequest;
import org.springframework.stereotype.Component;
import org.springframework.util.AntPathMatcher;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.List;
import java.util.Set;

/**
 * 1. removes X-User-* headers sent by the client (they could be forged),
 * 2. requires a valid, non-voided access token unless the rule says "public",
 * 3. requires the permission named by the first matching rule (no rule = 403, default deny),
 * 4. forwards the verified identity to the services as X-User-Id / X-User-Email / X-User-Permissions.
 */
@Component
public class JwtAuthGatewayFilter implements GlobalFilter, Ordered {
    private final SecurityProperties props;
    private final byte[] secret;
    private final ReactiveStringRedisTemplate redis;
    private final AntPathMatcher matcher = new AntPathMatcher();

    public JwtAuthGatewayFilter(SecurityProperties props, ReactiveStringRedisTemplate redis) {
        this.props = props;
        this.redis = redis;
        this.secret = props.jwtSecret() == null ? new byte[0] : props.jwtSecret().getBytes(StandardCharsets.UTF_8);
        if (secret.length < 32) throw new IllegalStateException("JWT_SECRET must be set and at least 32 bytes long.");
    }

    @Override
    public int getOrder() { return -100; }

    @Override
    public Mono<Void> filter(ServerWebExchange exchange, GatewayFilterChain chain) {
        ServerHttpRequest original = exchange.getRequest();
        ServerHttpRequest clean = original.mutate().headers(h -> {
            h.remove("X-User-Id"); h.remove("X-User-Email"); h.remove("X-User-Permissions");
            h.remove("X-Training-Key"); // never trust a client-supplied internal training credential
        }).build();
        String path = original.getPath().value();
        String method = original.getMethod().name();
        if (original.getMethod() == HttpMethod.OPTIONS || !path.startsWith("/api/")) {
            return chain.filter(exchange.mutate().request(clean).build());
        }
        SecurityProperties.Rule rule = props.rules().stream()
                .filter(r -> (r.method().equals("*") || r.method().equalsIgnoreCase(method)) && matcher.match(r.path(), path))
                .findFirst().orElse(null);
        if (rule == null) return reject(exchange, HttpStatus.FORBIDDEN);
        if (rule.permission().equals("public")) return chain.filter(exchange.mutate().request(clean).build());

        String header = original.getHeaders().getFirst("Authorization");
        if (header == null || !header.startsWith("Bearer ")) return reject(exchange, HttpStatus.UNAUTHORIZED);
        JWTClaimsSet claims = verify(header.substring(7));
        if (claims == null) return reject(exchange, HttpStatus.UNAUTHORIZED);

        List<String> perms;
        try { perms = claims.getStringListClaim("perms"); } catch (Exception e) { return reject(exchange, HttpStatus.UNAUTHORIZED); }
        Set<String> granted = perms == null ? Set.of() : Set.copyOf(perms);
        if (!rule.permission().equals("authenticated") && !granted.contains(rule.permission())) {
            return reject(exchange, HttpStatus.FORBIDDEN);
        }
        String userId = claims.getSubject();
        long issuedAt = claims.getIssueTime().toInstant().getEpochSecond();
        return redis.opsForValue().get("uva:" + userId).defaultIfEmpty("0").flatMap(value -> {
            if (issuedAt < Long.parseLong(value)) return reject(exchange, HttpStatus.UNAUTHORIZED);   // roles changed or signed out
            ServerHttpRequest forwarded = clean.mutate()
                    .header("X-User-Id", userId)
                    .header("X-User-Email", String.valueOf(claims.getClaim("email")))
                    .header("X-User-Permissions", String.join(",", granted)).build();
            ServerHttpRequest.Builder secured = forwarded.mutate();
            if (path.startsWith("/api/ai/v2/admin/") && granted.contains("role:manage")) {
                String trainingKey = System.getenv("TRAINING_API_KEY");
                if (trainingKey != null && !trainingKey.isBlank()) secured.header("X-Training-Key", trainingKey);
            }
            return chain.filter(exchange.mutate().request(secured.build()).build());
        });
    }

    private JWTClaimsSet verify(String token) {
        try {
            SignedJWT jwt = SignedJWT.parse(token);
            if (!JWSAlgorithm.HS256.equals(jwt.getHeader().getAlgorithm()) || !jwt.verify(new MACVerifier(secret))) return null;
            JWTClaimsSet c = jwt.getJWTClaimsSet();
            if (c.getExpirationTime() == null || c.getIssueTime() == null || c.getSubject() == null
                    || c.getExpirationTime().toInstant().isBefore(Instant.now())) return null;
            return c;
        } catch (Exception e) {
            return null;
        }
    }

    private Mono<Void> reject(ServerWebExchange exchange, HttpStatus status) {
        exchange.getResponse().setStatusCode(status);
        return exchange.getResponse().setComplete();
    }
}

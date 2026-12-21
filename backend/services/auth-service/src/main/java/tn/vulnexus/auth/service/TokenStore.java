package tn.vulnexus.auth.service;

import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;
import tn.vulnexus.auth.config.AuthProperties;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.HexFormat;
import java.util.Set;
import java.util.UUID;

/** Everything kept in Redis: refresh tokens, "tokens before X are void" markers, login throttling. */
@Service
public class TokenStore {
    private static final int MAX_FAILED_LOGINS = 5;
    private static final Duration LOCK_WINDOW = Duration.ofMinutes(15);
    private static final SecureRandom RANDOM = new SecureRandom();

    private final StringRedisTemplate redis;
    private final AuthProperties props;

    public TokenStore(StringRedisTemplate redis, AuthProperties props) {
        this.redis = redis;
        this.props = props;
    }

    public static String randomToken() {
        byte[] bytes = new byte[32];
        RANDOM.nextBytes(bytes);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }

    public static String sha256(String value) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    // ---- refresh tokens (only the hash is stored; each use rotates the token)
    public String newRefreshToken(UUID userId) {
        String token = randomToken();
        Duration ttl = Duration.ofDays(props.refreshTtlDays());
        redis.opsForValue().set("rt:" + sha256(token), userId.toString(), ttl);
        redis.opsForSet().add("rtu:" + userId, sha256(token));
        redis.expire("rtu:" + userId, ttl);
        return token;
    }

    /** Returns the owner and deletes the token, so a refresh token works once. */
    public UUID consumeRefreshToken(String token) {
        String hash = sha256(token);
        String userId = redis.opsForValue().getAndDelete("rt:" + hash);
        if (userId == null) return null;
        redis.opsForSet().remove("rtu:" + userId, hash);
        return UUID.fromString(userId);
    }

    public void revokeAllRefreshTokens(UUID userId) {
        Set<String> hashes = redis.opsForSet().members("rtu:" + userId);
        if (hashes != null) hashes.forEach(h -> redis.delete("rt:" + h));
        redis.delete("rtu:" + userId);
    }

    // ---- invalidate access tokens issued before now (role change, disable, logout everywhere)
    public void invalidateAccessTokens(UUID userId) {
        redis.opsForValue().set("uva:" + userId, String.valueOf(Instant.now().getEpochSecond() + 1),
                Duration.ofMinutes(props.accessTtlMinutes() + 1L));
    }

    public boolean isAccessTokenVoid(UUID userId, Instant issuedAt) {
        String value = redis.opsForValue().get("uva:" + userId);
        return value != null && issuedAt.getEpochSecond() < Long.parseLong(value);
    }

    // ---- login throttling and resend limit
    public boolean isLoginLocked(String email) {
        String v = redis.opsForValue().get("la:" + email);
        return v != null && Integer.parseInt(v) >= MAX_FAILED_LOGINS;
    }

    public void recordFailedLogin(String email) {
        Long n = redis.opsForValue().increment("la:" + email);
        if (n != null && n == 1) redis.expire("la:" + email, LOCK_WINDOW);
    }

    public void clearFailedLogins(String email) { redis.delete("la:" + email); }

    /** True the first time within 60 seconds. */
    public boolean allowResend(String email) {
        return Boolean.TRUE.equals(redis.opsForValue().setIfAbsent("rs:" + email, "1", Duration.ofSeconds(60)));
    }
}

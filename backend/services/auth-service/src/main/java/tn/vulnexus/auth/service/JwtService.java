package tn.vulnexus.auth.service;

import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.JWSHeader;
import com.nimbusds.jose.crypto.MACSigner;
import com.nimbusds.jose.crypto.MACVerifier;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;
import org.springframework.stereotype.Service;
import tn.vulnexus.auth.config.AuthProperties;
import tn.vulnexus.auth.entity.UserEntity;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.*;
import java.util.stream.Collectors;

/** HS256 access tokens. The api-gateway verifies them with the same secret. */
@Service
public class JwtService {
    private final byte[] secret;
    private final AuthProperties props;

    public JwtService(AuthProperties props) {
        this.props = props;
        this.secret = props.jwtSecret() == null ? new byte[0] : props.jwtSecret().getBytes(StandardCharsets.UTF_8);
        if (secret.length < 32) throw new IllegalStateException("JWT_SECRET must be set and at least 32 bytes long.");
    }

    public static Set<String> permissionsOf(UserEntity user) {
        return user.getRoles().stream().flatMap(r -> r.getPermissions().stream()).map(p -> p.getName())
                .collect(Collectors.toCollection(TreeSet::new));
    }

    public String issue(UserEntity user) {
        try {
            Instant now = Instant.now();
            List<String> roles = user.getRoles().stream().map(r -> r.getName()).sorted().toList();
            JWTClaimsSet claims = new JWTClaimsSet.Builder()
                    .subject(user.getId().toString()).claim("email", user.getEmail())
                    .claim("roles", roles).claim("perms", new ArrayList<>(permissionsOf(user)))
                    .jwtID(UUID.randomUUID().toString()).issueTime(Date.from(now))
                    .expirationTime(Date.from(now.plusSeconds(props.accessTtlMinutes() * 60L))).build();
            SignedJWT jwt = new SignedJWT(new JWSHeader(JWSAlgorithm.HS256), claims);
            jwt.sign(new MACSigner(secret));
            return jwt.serialize();
        } catch (Exception e) {
            throw new IllegalStateException("Unable to sign the access token.", e);
        }
    }

    public long accessTtlSeconds() { return props.accessTtlMinutes() * 60L; }

    /** Empty when the token is malformed, has another algorithm, a bad signature, or is expired. */
    public Optional<AccessClaims> verify(String token) {
        try {
            SignedJWT jwt = SignedJWT.parse(token);
            if (!JWSAlgorithm.HS256.equals(jwt.getHeader().getAlgorithm()) || !jwt.verify(new MACVerifier(secret))) return Optional.empty();
            JWTClaimsSet c = jwt.getJWTClaimsSet();
            if (c.getExpirationTime() == null || c.getExpirationTime().toInstant().isBefore(Instant.now())) return Optional.empty();
            List<String> roles = c.getStringListClaim("roles");
            List<String> perms = c.getStringListClaim("perms");
            return Optional.of(new AccessClaims(UUID.fromString(c.getSubject()), c.getStringClaim("email"),
                    roles == null ? List.of() : roles, perms == null ? Set.of() : new HashSet<>(perms),
                    c.getIssueTime().toInstant()));
        } catch (Exception e) {
            return Optional.empty();
        }
    }
}

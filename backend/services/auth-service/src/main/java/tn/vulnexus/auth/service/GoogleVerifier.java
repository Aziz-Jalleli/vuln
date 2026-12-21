package tn.vulnexus.auth.service;

import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.jwk.source.JWKSource;
import com.nimbusds.jose.jwk.source.RemoteJWKSet;
import com.nimbusds.jose.proc.JWSVerificationKeySelector;
import com.nimbusds.jose.proc.SecurityContext;
import com.nimbusds.jose.util.DefaultResourceRetriever;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.proc.DefaultJWTProcessor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import tn.vulnexus.auth.config.AuthProperties;
import tn.vulnexus.auth.web.ApiException;

import java.net.URI;
import java.util.List;

/** Verifies a Google ID token (signature against Google's public keys, issuer, audience, expiry, verified email). */
@Service
public class GoogleVerifier {
    public record GoogleIdentity(String subject, String email, String name) { }

    private final AuthProperties props;
    private final DefaultJWTProcessor<SecurityContext> processor = new DefaultJWTProcessor<>();

    public GoogleVerifier(AuthProperties props) throws Exception {
        this.props = props;
        JWKSource<SecurityContext> keys = new RemoteJWKSet<>(URI.create("https://www.googleapis.com/oauth2/v3/certs").toURL(),
                new DefaultResourceRetriever(3000, 3000, 51200));
        processor.setJWSKeySelector(new JWSVerificationKeySelector<>(JWSAlgorithm.RS256, keys));
    }

    public GoogleIdentity verify(String idToken) {
        if (props.googleClientId().isBlank()) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "GOOGLE_NOT_CONFIGURED", "Google sign-in is not configured.");
        }
        try {
            JWTClaimsSet c = processor.process(idToken, null);   // checks signature and expiry
            String issuer = c.getIssuer();
            List<String> audience = c.getAudience();
            boolean issuerOk = "https://accounts.google.com".equals(issuer) || "accounts.google.com".equals(issuer);
            if (!issuerOk || audience == null || !audience.contains(props.googleClientId())
                    || !Boolean.TRUE.equals(c.getBooleanClaim("email_verified")) || c.getStringClaim("email") == null) {
                throw new IllegalArgumentException("claims rejected");
            }
            return new GoogleIdentity(c.getSubject(), c.getStringClaim("email").toLowerCase(), c.getStringClaim("name"));
        } catch (ApiException e) {
            throw e;
        } catch (Exception e) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "INVALID_GOOGLE_TOKEN", "The Google token is not valid.");
        }
    }
}

package tn.vulnexus.auth.config;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

@ConfigurationProperties(prefix = "vulnexus.auth")
public record AuthProperties(
        String jwtSecret,
        @DefaultValue("15") int accessTtlMinutes,
        @DefaultValue("7") int refreshTtlDays,
        @DefaultValue("") String googleClientId,
        @DefaultValue("http://localhost:8080/api/auth/verify-email?token=%s") String verifyUrlTemplate,
        @DefaultValue("") String mailFrom,
        @DefaultValue("") String adminEmail,
        @DefaultValue("") String adminPassword,
        @DefaultValue("false") boolean logVerificationLinks) {
}

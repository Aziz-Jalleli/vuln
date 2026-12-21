package tn.vulnexus.gateway.security;

import org.springframework.boot.context.properties.ConfigurationProperties;

import java.util.List;

@ConfigurationProperties(prefix = "vulnexus.security")
public record SecurityProperties(String jwtSecret, List<Rule> rules) {
    /** method: GET, POST, ... or "*". path: Ant pattern. permission: "public", "authenticated" or a permission name. */
    public record Rule(String method, String path, String permission) { }

    public SecurityProperties {
        rules = rules == null ? List.of() : List.copyOf(rules);
    }
}

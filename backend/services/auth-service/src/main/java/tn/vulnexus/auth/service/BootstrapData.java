package tn.vulnexus.auth.service;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;
import tn.vulnexus.auth.config.AuthProperties;
import tn.vulnexus.auth.entity.PermissionEntity;
import tn.vulnexus.auth.entity.RoleEntity;
import tn.vulnexus.auth.entity.UserEntity;
import tn.vulnexus.auth.repository.Repositories.*;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Creates the permission catalogue, the two built-in roles and, if configured, the first administrator. */
@Component
public class BootstrapData implements ApplicationRunner {
    private static final Logger log = LoggerFactory.getLogger(BootstrapData.class);
    /** Every permission the platform checks. The api-gateway rules refer to these exact names. */
    static final Map<String, String> PERMISSIONS = new LinkedHashMap<>();
    static {
        PERMISSIONS.put("project:create", "Create projects");
        PERMISSIONS.put("project:read", "View own projects");
        PERMISSIONS.put("project:read-all", "View every user's projects");
        PERMISSIONS.put("scan:create", "Upload manifests and start scans");
        PERMISSIONS.put("scan:read", "View own scan results");
        PERMISSIONS.put("scan:read-all", "View every user's scans");
        PERMISSIONS.put("vuln:read", "Query the vulnerability watch service");
        PERMISSIONS.put("graph:read", "Build dependency graphs");
        PERMISSIONS.put("ai:use", "Call the AI prediction service directly");
        PERMISSIONS.put("rag:use", "Ask questions grounded in indexed Vulnexus evidence");
        PERMISSIONS.put("user:manage", "List, enable, disable users and assign roles");
        PERMISSIONS.put("role:manage", "Create roles and edit their permissions");
    }
    private static final List<String> USER_PERMISSIONS = List.of("project:create", "project:read", "scan:create", "scan:read", "vuln:read", "graph:read", "rag:use");

    private final PermissionRepository permissions;
    private final RoleRepository roles;
    private final UserRepository users;
    private final PasswordEncoder encoder;
    private final AuthProperties props;

    public BootstrapData(PermissionRepository permissions, RoleRepository roles, UserRepository users,
                         PasswordEncoder encoder, AuthProperties props) {
        this.permissions = permissions; this.roles = roles; this.users = users; this.encoder = encoder; this.props = props;
    }

    @Override
    @Transactional
    public void run(ApplicationArguments args) {
        PERMISSIONS.forEach((name, description) -> {
            if (permissions.findByName(name).isEmpty()) permissions.save(new PermissionEntity(name, description));
        });
        RoleEntity userRole = roles.findByName("USER").orElseGet(() -> {
            RoleEntity r = new RoleEntity("USER", true);
            USER_PERMISSIONS.forEach(p -> r.getPermissions().add(permissions.findByName(p).orElseThrow()));
            return roles.save(r);
        });
        USER_PERMISSIONS.forEach(p -> userRole.getPermissions().add(permissions.findByName(p).orElseThrow()));
        roles.save(userRole);
        RoleEntity adminRole = roles.findByName("ADMIN").orElseGet(() -> roles.save(new RoleEntity("ADMIN", true)));
        permissions.findAll().forEach(p -> adminRole.getPermissions().add(p));   // ADMIN always holds every permission

        String email = props.adminEmail().trim().toLowerCase();
        if (email.isBlank()) {
            if (users.count() == 0) log.warn("No administrator exists. Set ADMIN_EMAIL and ADMIN_PASSWORD for the first start.");
            return;
        }
        if (users.findByEmail(email).isEmpty()) {
            if (props.adminPassword().length() < 12) {
                log.error("ADMIN_PASSWORD must be at least 12 characters: administrator not created.");
                return;
            }
            UserEntity admin = new UserEntity();
            admin.setEmail(email);
            admin.setDisplayName("Administrator");
            admin.setPasswordHash(encoder.encode(props.adminPassword()));
            admin.setEmailVerified(true);
            admin.getRoles().add(adminRole);
            admin.getRoles().add(userRole);
            users.save(admin);
            log.info("Administrator {} created. Remove ADMIN_PASSWORD from the environment and change the password.", email);
        }
    }
}

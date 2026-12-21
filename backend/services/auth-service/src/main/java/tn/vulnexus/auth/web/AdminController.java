package tn.vulnexus.auth.web;

import jakarta.validation.Valid;
import org.springframework.data.domain.Page;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;
import tn.vulnexus.auth.dto.Dtos.*;
import tn.vulnexus.auth.service.AccessClaims;
import tn.vulnexus.auth.service.AdminService;

import java.util.List;
import java.util.UUID;

@RestController
@RequestMapping("/admin")
public class AdminController {
    private final AdminService admin;

    public AdminController(AdminService admin) { this.admin = admin; }

    private static UUID actor(Authentication a) { return ((AccessClaims) a.getPrincipal()).userId(); }

    @GetMapping("/users")
    @PreAuthorize("hasAuthority('user:manage')")
    public Page<UserView> users(@RequestParam(defaultValue = "0") int page, @RequestParam(defaultValue = "20") int size) {
        return admin.listUsers(page, size);
    }

    @PutMapping("/users/{id}/roles")
    @PreAuthorize("hasAuthority('user:manage')")
    public UserView setRoles(Authentication a, @PathVariable UUID id, @Valid @RequestBody SetRolesRequest body) {
        return admin.setRoles(actor(a), id, body.roles());
    }

    @PutMapping("/users/{id}/enabled")
    @PreAuthorize("hasAuthority('user:manage')")
    public UserView setEnabled(Authentication a, @PathVariable UUID id, @RequestBody SetEnabledRequest body) {
        return admin.setEnabled(actor(a), id, body.enabled());
    }

    @GetMapping("/roles")
    @PreAuthorize("hasAuthority('role:manage')")
    public List<RoleView> roles() { return admin.listRoles(); }

    @PostMapping("/roles")
    @PreAuthorize("hasAuthority('role:manage')")
    public RoleView createRole(@Valid @RequestBody CreateRoleRequest body) { return admin.createRole(body); }

    @PutMapping("/roles/{id}/permissions")
    @PreAuthorize("hasAuthority('role:manage')")
    public RoleView setPermissions(@PathVariable UUID id, @Valid @RequestBody SetPermissionsRequest body) {
        return admin.setPermissions(id, body.permissions());
    }

    @DeleteMapping("/roles/{id}")
    @PreAuthorize("hasAuthority('role:manage')")
    public ResponseEntity<Void> deleteRole(@PathVariable UUID id) {
        admin.deleteRole(id);
        return ResponseEntity.noContent().build();
    }

    @GetMapping("/permissions")
    @PreAuthorize("hasAuthority('role:manage')")
    public List<PermissionView> permissions() { return admin.listPermissions(); }
}

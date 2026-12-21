package tn.vulnexus.auth.service;

import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tn.vulnexus.auth.dto.Dtos.*;
import tn.vulnexus.auth.entity.PermissionEntity;
import tn.vulnexus.auth.entity.RoleEntity;
import tn.vulnexus.auth.entity.UserEntity;
import tn.vulnexus.auth.repository.Repositories.*;
import tn.vulnexus.auth.web.ApiException;

import java.util.*;

@Service
public class AdminService {
    public static final String ADMIN_ROLE = "ADMIN";
    private final UserRepository users;
    private final RoleRepository roles;
    private final PermissionRepository permissions;
    private final TokenStore tokens;

    public AdminService(UserRepository users, RoleRepository roles, PermissionRepository permissions, TokenStore tokens) {
        this.users = users; this.roles = roles; this.permissions = permissions; this.tokens = tokens;
    }

    @Transactional(readOnly = true)
    public Page<UserView> listUsers(int page, int size) {
        return users.findAll(PageRequest.of(Math.max(page, 0), Math.min(Math.max(size, 1), 100), Sort.by("createdAt").descending()))
                .map(AuthService::view);
    }

    @Transactional
    public UserView setRoles(UUID actorId, UUID userId, Set<String> roleNames) {
        UserEntity user = users.findById(userId).orElseThrow(this::notFound);
        Set<RoleEntity> newRoles = new HashSet<>();
        for (String name : roleNames) newRoles.add(roles.findByName(name).orElseThrow(() ->
                new ApiException(HttpStatus.BAD_REQUEST, "UNKNOWN_ROLE", "Unknown role: " + name)));
        boolean losesAdmin = user.getRoles().stream().anyMatch(r -> r.getName().equals(ADMIN_ROLE))
                && newRoles.stream().noneMatch(r -> r.getName().equals(ADMIN_ROLE));
        if (losesAdmin && (userId.equals(actorId) || users.countByEnabledTrueAndRoles_Name(ADMIN_ROLE) <= 1)) {
            throw new ApiException(HttpStatus.CONFLICT, "LAST_ADMIN", "You cannot remove the ADMIN role from yourself or from the last administrator.");
        }
        user.getRoles().clear();
        user.getRoles().addAll(newRoles);
        tokens.invalidateAccessTokens(userId);        // new permissions apply on the next token
        return AuthService.view(user);
    }

    @Transactional
    public UserView setEnabled(UUID actorId, UUID userId, boolean enabled) {
        UserEntity user = users.findById(userId).orElseThrow(this::notFound);
        if (!enabled) {
            boolean isAdmin = user.getRoles().stream().anyMatch(r -> r.getName().equals(ADMIN_ROLE));
            if (userId.equals(actorId) || (isAdmin && users.countByEnabledTrueAndRoles_Name(ADMIN_ROLE) <= 1)) {
                throw new ApiException(HttpStatus.CONFLICT, "LAST_ADMIN", "You cannot disable yourself or the last administrator.");
            }
            tokens.revokeAllRefreshTokens(userId);
            tokens.invalidateAccessTokens(userId);
        }
        user.setEnabled(enabled);
        return AuthService.view(user);
    }

    @Transactional(readOnly = true)
    public List<RoleView> listRoles() {
        return roles.findAll(Sort.by("name")).stream().map(this::view).toList();
    }

    @Transactional(readOnly = true)
    public List<PermissionView> listPermissions() {
        return permissions.findAll(Sort.by("name")).stream().map(p -> new PermissionView(p.getName(), p.getDescription())).toList();
    }

    @Transactional
    public RoleView createRole(CreateRoleRequest request) {
        String name = request.name().trim().toUpperCase().replaceAll("[^A-Z0-9_]", "_");
        if (roles.findByName(name).isPresent()) throw new ApiException(HttpStatus.CONFLICT, "ROLE_EXISTS", "This role already exists.");
        RoleEntity role = new RoleEntity(name, false);
        role.getPermissions().addAll(resolve(request.permissions() == null ? Set.of() : request.permissions()));
        return view(roles.save(role));
    }

    @Transactional
    public RoleView setPermissions(UUID roleId, Set<String> names) {
        RoleEntity role = roles.findById(roleId).orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "NOT_FOUND", "Role not found."));
        if (role.getName().equals(ADMIN_ROLE)) {
            throw new ApiException(HttpStatus.CONFLICT, "ADMIN_ROLE_FIXED", "The ADMIN role always holds every permission.");
        }
        role.getPermissions().clear();
        role.getPermissions().addAll(resolve(names));
        users.findByRoles_Id(roleId).forEach(u -> tokens.invalidateAccessTokens(u.getId()));
        return view(role);
    }

    @Transactional
    public void deleteRole(UUID roleId) {
        RoleEntity role = roles.findById(roleId).orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "NOT_FOUND", "Role not found."));
        if (role.isBuiltIn()) throw new ApiException(HttpStatus.CONFLICT, "BUILT_IN_ROLE", "Built-in roles cannot be deleted.");
        List<UserEntity> holders = users.findByRoles_Id(roleId);
        holders.forEach(u -> { u.getRoles().remove(role); tokens.invalidateAccessTokens(u.getId()); });
        roles.delete(role);
    }

    private Set<PermissionEntity> resolve(Set<String> names) {
        Set<PermissionEntity> result = new HashSet<>();
        for (String name : names) result.add(permissions.findByName(name).orElseThrow(() ->
                new ApiException(HttpStatus.BAD_REQUEST, "UNKNOWN_PERMISSION", "Unknown permission: " + name)));
        return result;
    }

    private RoleView view(RoleEntity r) {
        return new RoleView(r.getId(), r.getName(), r.isBuiltIn(), r.getPermissions().stream().map(p -> p.getName()).sorted().toList());
    }

    private ApiException notFound() { return new ApiException(HttpStatus.NOT_FOUND, "NOT_FOUND", "User not found."); }
}

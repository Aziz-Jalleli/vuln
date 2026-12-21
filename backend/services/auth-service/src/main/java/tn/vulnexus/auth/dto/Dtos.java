package tn.vulnexus.auth.dto;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

import java.util.List;
import java.util.Set;
import java.util.UUID;

public final class Dtos {
    private Dtos() { }

    public record RegisterRequest(@NotBlank @Email @Size(max = 254) String email,
                                  @NotBlank @Size(min = 10, max = 72) String password,
                                  @Size(max = 100) String displayName) { }
    public record LoginRequest(@NotBlank @Email String email, @NotBlank @Size(max = 72) String password) { }
    public record RefreshRequest(@NotBlank String refreshToken) { }
    public record GoogleLoginRequest(@NotBlank String idToken) { }
    public record VerifyEmailRequest(@NotBlank String token) { }
    public record ResendRequest(@NotBlank @Email String email) { }

    public record UserView(UUID id, String email, String displayName, boolean emailVerified, boolean enabled,
                           List<String> roles, List<String> permissions) { }
    public record TokenResponse(String accessToken, String refreshToken, String tokenType, long expiresInSeconds, UserView user) { }
    public record MessageResponse(String message) { }

    public record SetRolesRequest(@jakarta.validation.constraints.NotNull Set<String> roles) { }
    public record SetEnabledRequest(boolean enabled) { }
    public record CreateRoleRequest(@NotBlank @Size(max = 60) String name, Set<String> permissions) { }
    public record SetPermissionsRequest(@jakarta.validation.constraints.NotNull Set<String> permissions) { }
    public record RoleView(UUID id, String name, boolean builtIn, List<String> permissions) { }
    public record PermissionView(String name, String description) { }
}

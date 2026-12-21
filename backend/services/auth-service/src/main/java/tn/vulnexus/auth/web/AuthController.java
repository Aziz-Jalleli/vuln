package tn.vulnexus.auth.web;

import jakarta.validation.Valid;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;
import tn.vulnexus.auth.dto.Dtos.*;
import tn.vulnexus.auth.service.AccessClaims;
import tn.vulnexus.auth.service.AuthService;

@RestController
@RequestMapping("/auth")
public class AuthController {
    private final AuthService auth;

    public AuthController(AuthService auth) { this.auth = auth; }

    @PostMapping("/register")
    public MessageResponse register(@Valid @RequestBody RegisterRequest request) { return auth.register(request); }

    /** Opened from the link in the email. */
    @GetMapping("/verify-email")
    public MessageResponse verifyLink(@RequestParam("token") String token) { return auth.verifyEmail(token); }

    /** Same thing for a front-end that reads the token from its own page. */
    @PostMapping("/verify-email")
    public MessageResponse verify(@Valid @RequestBody VerifyEmailRequest request) { return auth.verifyEmail(request.token()); }

    @PostMapping("/resend-verification")
    public MessageResponse resend(@Valid @RequestBody ResendRequest request) { return auth.resend(request.email()); }

    @PostMapping("/login")
    public TokenResponse login(@Valid @RequestBody LoginRequest request) { return auth.login(request); }

    @PostMapping("/google")
    public TokenResponse google(@Valid @RequestBody GoogleLoginRequest request) { return auth.loginWithGoogle(request.idToken()); }

    @PostMapping("/refresh")
    public TokenResponse refresh(@Valid @RequestBody RefreshRequest request) { return auth.refresh(request.refreshToken()); }

    @PostMapping("/logout")
    public MessageResponse logout(@Valid @RequestBody RefreshRequest request) {
        auth.logout(request.refreshToken());
        return new MessageResponse("Signed out.");
    }

    @PostMapping("/logout-all")
    public MessageResponse logoutAll(Authentication authentication) {
        auth.logoutEverywhere(((AccessClaims) authentication.getPrincipal()).userId());
        return new MessageResponse("Signed out everywhere.");
    }

    @GetMapping("/me")
    public UserView me(Authentication authentication) { return auth.me(((AccessClaims) authentication.getPrincipal()).userId()); }
}

package tn.vulnexus.auth.service;

import org.springframework.http.HttpStatus;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tn.vulnexus.auth.dto.Dtos.*;
import tn.vulnexus.auth.entity.UserEntity;
import tn.vulnexus.auth.entity.VerificationTokenEntity;
import tn.vulnexus.auth.repository.Repositories.*;
import tn.vulnexus.auth.web.ApiException;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.UUID;

@Service
public class AuthService {
    public static final String DEFAULT_ROLE = "USER";
    // Compared against when the e-mail is unknown, so a missing account takes as long as a wrong password.
    private final String dummyHash;

    private final UserRepository users;
    private final RoleRepository roles;
    private final VerificationTokenRepository verificationTokens;
    private final PasswordEncoder encoder;
    private final JwtService jwt;
    private final TokenStore tokens;
    private final EmailService email;
    private final GoogleVerifier google;

    public AuthService(UserRepository users, RoleRepository roles, VerificationTokenRepository verificationTokens,
                       PasswordEncoder encoder, JwtService jwt, TokenStore tokens, EmailService email, GoogleVerifier google) {
        this.users = users; this.roles = roles; this.verificationTokens = verificationTokens;
        this.encoder = encoder; this.jwt = jwt; this.tokens = tokens; this.email = email; this.google = google;
        this.dummyHash = encoder.encode("not-a-real-password");
    }

    public static String normalize(String email) { return email.trim().toLowerCase(); }

    public static UserView view(UserEntity u) {
        return new UserView(u.getId(), u.getEmail(), u.getDisplayName(), u.isEmailVerified(), u.isEnabled(),
                u.getRoles().stream().map(r -> r.getName()).sorted().toList(), JwtService.permissionsOf(u).stream().toList());
    }

    /** Same answer whether or not the e-mail is already registered, so the endpoint cannot be used to list accounts. */
    @Transactional
    public MessageResponse register(RegisterRequest request) {
        String mail = normalize(request.email());
        if (users.findByEmail(mail).isEmpty()) {
            UserEntity user = new UserEntity();
            user.setEmail(mail);
            user.setPasswordHash(encoder.encode(request.password()));
            user.setDisplayName(request.displayName());
            user.getRoles().add(roles.findByName(DEFAULT_ROLE).orElseThrow());
            users.save(user);
            sendVerification(user);
        }
        return new MessageResponse("If this address can be registered, a confirmation email has been sent.");
    }

    @Transactional
    public MessageResponse resend(String rawEmail) {
        String mail = normalize(rawEmail);
        if (tokens.allowResend(mail)) {
            users.findByEmail(mail).filter(u -> !u.isEmailVerified() && u.isEnabled()).ifPresent(this::sendVerification);
        }
        return new MessageResponse("If this account needs confirmation, a new email has been sent.");
    }

    private void sendVerification(UserEntity user) {
        verificationTokens.deleteByUserId(user.getId());
        String token = TokenStore.randomToken();
        verificationTokens.save(new VerificationTokenEntity(user.getId(), TokenStore.sha256(token), Instant.now().plus(24, ChronoUnit.HOURS)));
        email.sendVerification(user.getEmail(), token);
    }

    @Transactional
    public MessageResponse verifyEmail(String token) {
        VerificationTokenEntity stored = verificationTokens.findByTokenHash(TokenStore.sha256(token))
                .orElseThrow(() -> new ApiException(HttpStatus.BAD_REQUEST, "INVALID_TOKEN", "This confirmation link is invalid or already used."));
        if (stored.getExpiresAt().isBefore(Instant.now())) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "TOKEN_EXPIRED", "This confirmation link has expired. Request a new one.");
        }
        UserEntity user = users.findById(stored.getUserId()).orElseThrow();
        user.setEmailVerified(true);
        verificationTokens.deleteByUserId(user.getId());
        return new MessageResponse("Email confirmed. You can sign in.");
    }

    @Transactional
    public TokenResponse login(LoginRequest request) {
        String mail = normalize(request.email());
        if (tokens.isLoginLocked(mail)) {
            throw new ApiException(HttpStatus.TOO_MANY_REQUESTS, "TOO_MANY_ATTEMPTS", "Too many failed attempts. Try again in 15 minutes.");
        }
        UserEntity user = users.findByEmail(mail).orElse(null);
        boolean ok;
        if (user == null || user.getPasswordHash() == null) {
            encoder.matches(request.password(), dummyHash);   // same work as a real check
            ok = false;
        } else {
            ok = encoder.matches(request.password(), user.getPasswordHash());
        }
        if (!ok) {
            tokens.recordFailedLogin(mail);
            throw new ApiException(HttpStatus.UNAUTHORIZED, "BAD_CREDENTIALS", "Invalid email or password.");
        }
        if (!user.isEnabled()) throw new ApiException(HttpStatus.FORBIDDEN, "ACCOUNT_DISABLED", "This account is disabled.");
        if (!user.isEmailVerified()) throw new ApiException(HttpStatus.FORBIDDEN, "EMAIL_NOT_VERIFIED", "Confirm your email address first.");
        tokens.clearFailedLogins(mail);
        return issue(user);
    }

    @Transactional
    public TokenResponse loginWithGoogle(String idToken) {
        GoogleVerifier.GoogleIdentity identity = google.verify(idToken);
        UserEntity user = users.findByGoogleSub(identity.subject()).orElse(null);
        if (user == null) user = users.findByEmail(identity.email()).orElse(null);
        if (user == null) {
            user = new UserEntity();
            user.setEmail(identity.email());
            user.setDisplayName(identity.name());
            user.getRoles().add(roles.findByName(DEFAULT_ROLE).orElseThrow());
        } else if (!user.isEmailVerified()) {
            // Someone registered this address with a password but never proved they own it. Google proves it,
            // so the pre-registered password is dropped.
            user.setPasswordHash(null);
        }
        user.setGoogleSub(identity.subject());
        user.setEmailVerified(true);
        users.save(user);
        if (!user.isEnabled()) throw new ApiException(HttpStatus.FORBIDDEN, "ACCOUNT_DISABLED", "This account is disabled.");
        return issue(user);
    }

    @Transactional
    public TokenResponse refresh(String refreshToken) {
        UUID userId = tokens.consumeRefreshToken(refreshToken);
        UserEntity user = userId == null ? null : users.findById(userId).orElse(null);
        if (user == null || !user.isEnabled()) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "INVALID_REFRESH_TOKEN", "Sign in again.");
        }
        return issue(user);
    }

    public void logout(String refreshToken) { tokens.consumeRefreshToken(refreshToken); }

    public void logoutEverywhere(UUID userId) {
        tokens.revokeAllRefreshTokens(userId);
        tokens.invalidateAccessTokens(userId);
    }

    @Transactional(readOnly = true)
    public UserView me(UUID userId) {
        return view(users.findById(userId).orElseThrow(() -> new ApiException(HttpStatus.UNAUTHORIZED, "UNKNOWN_USER", "Sign in again.")));
    }

    private TokenResponse issue(UserEntity user) {
        return new TokenResponse(jwt.issue(user), tokens.newRefreshToken(user.getId()), "Bearer", jwt.accessTtlSeconds(), view(user));
    }
}

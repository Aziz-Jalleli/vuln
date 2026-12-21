package tn.vulnexus.auth.entity;

import jakarta.persistence.*;
import java.time.Instant;
import java.util.UUID;

/** Stores only the SHA-256 of the emailed token, never the token itself. */
@Entity
@Table(name = "verification_tokens", indexes = @Index(columnList = "tokenHash", unique = true))
public class VerificationTokenEntity {
    @Id @GeneratedValue(strategy = GenerationType.UUID)
    private UUID id;
    @Column(nullable = false)
    private UUID userId;
    @Column(nullable = false, length = 64)
    private String tokenHash;
    @Column(nullable = false)
    private Instant expiresAt;

    protected VerificationTokenEntity() { }
    public VerificationTokenEntity(UUID userId, String tokenHash, Instant expiresAt) {
        this.userId = userId; this.tokenHash = tokenHash; this.expiresAt = expiresAt;
    }
    public UUID getUserId() { return userId; }
    public Instant getExpiresAt() { return expiresAt; }
}

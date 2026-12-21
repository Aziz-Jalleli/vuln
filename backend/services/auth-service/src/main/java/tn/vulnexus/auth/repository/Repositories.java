package tn.vulnexus.auth.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import tn.vulnexus.auth.entity.*;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

public final class Repositories {
    private Repositories() { }

    public interface UserRepository extends JpaRepository<UserEntity, UUID> {
        Optional<UserEntity> findByEmail(String email);
        Optional<UserEntity> findByGoogleSub(String googleSub);
        List<UserEntity> findByRoles_Id(UUID roleId);
        long countByEnabledTrueAndRoles_Name(String roleName);
    }

    public interface RoleRepository extends JpaRepository<RoleEntity, UUID> {
        Optional<RoleEntity> findByName(String name);
    }

    public interface PermissionRepository extends JpaRepository<PermissionEntity, UUID> {
        Optional<PermissionEntity> findByName(String name);
    }

    public interface VerificationTokenRepository extends JpaRepository<VerificationTokenEntity, UUID> {
        Optional<VerificationTokenEntity> findByTokenHash(String tokenHash);
        @Modifying
        @Query("delete from VerificationTokenEntity t where t.userId = :userId")
        void deleteByUserId(UUID userId);
    }
}

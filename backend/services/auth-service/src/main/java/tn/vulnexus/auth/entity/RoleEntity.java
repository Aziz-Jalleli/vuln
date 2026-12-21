package tn.vulnexus.auth.entity;

import jakarta.persistence.*;
import java.util.HashSet;
import java.util.Set;
import java.util.UUID;

@Entity
@Table(name = "roles")
public class RoleEntity {
    @Id @GeneratedValue(strategy = GenerationType.UUID)
    private UUID id;
    @Column(nullable = false, unique = true, length = 60)
    private String name;
    @Column(nullable = false)
    private boolean builtIn;
    @ManyToMany(fetch = FetchType.EAGER)
    @JoinTable(name = "role_permissions", joinColumns = @JoinColumn(name = "role_id"),
            inverseJoinColumns = @JoinColumn(name = "permission_id"))
    private Set<PermissionEntity> permissions = new HashSet<>();

    protected RoleEntity() { }
    public RoleEntity(String name, boolean builtIn) { this.name = name; this.builtIn = builtIn; }
    public UUID getId() { return id; }
    public String getName() { return name; }
    public boolean isBuiltIn() { return builtIn; }
    public Set<PermissionEntity> getPermissions() { return permissions; }
}

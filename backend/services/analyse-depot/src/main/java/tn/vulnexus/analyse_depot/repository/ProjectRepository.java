package tn.vulnexus.analyse_depot.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import tn.vulnexus.analyse_depot.entity.ProjectEntity;

import java.util.List;
import java.util.UUID;

public interface ProjectRepository extends JpaRepository<ProjectEntity, UUID> {
    List<ProjectEntity> findByOwnerIdOrderByCreatedAtDesc(UUID ownerId);
    List<ProjectEntity> findAllByOrderByCreatedAtDesc();
}

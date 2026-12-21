package tn.vulnexus.analyse_depot.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import tn.vulnexus.analyse_depot.entity.ScanEntity;

import java.util.List;
import java.util.UUID;

/** Extra queries on scans, kept apart so the existing ScanRepository does not need to change. */
public interface ProjectScanRepository extends JpaRepository<ScanEntity, UUID> {
    List<ScanEntity> findByProjectIdOrderByCreatedAtDesc(UUID projectId);
    List<ScanEntity> findByProjectId(UUID projectId);
}

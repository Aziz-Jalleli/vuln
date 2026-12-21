package tn.vulnexus.analyse_depot.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import tn.vulnexus.analyse_depot.entity.ScanEntity;

import java.util.UUID;

public interface ScanRepository extends JpaRepository<ScanEntity, UUID> {}

package tn.vulnexus.analyse_depot.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import tn.vulnexus.analyse_depot.entity.DependencyEntity;

import java.util.List;
import java.util.UUID;

public interface DependencyRepository extends JpaRepository<DependencyEntity, Long> {
    List<DependencyEntity> findByScan_IdOrderByIdAsc(UUID scanId);

    @Modifying
    @Query("delete from DependencyEntity d where d.scan.id = :scanId")
    int deleteAllForScan(@Param("scanId") UUID scanId);
}

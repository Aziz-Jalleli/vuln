package tn.vulnexus.analyse_depot.service;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tn.vulnexus.analyse_depot.repository.DependencyRepository;
import tn.vulnexus.analyse_depot.repository.ScanRepository;
import tn.vulnexus.analyse_depot.repository.VulnerabilityRepository;

import java.util.UUID;

/** Removes scan rows in child-to-parent order; does not depend on DB-specific ON DELETE CASCADE setup. */
@Service
public class ScanCleanupService {
    private final VulnerabilityRepository vulnerabilities;
    private final DependencyRepository dependencies;
    private final ScanRepository scans;

    public ScanCleanupService(VulnerabilityRepository vulnerabilities,
                              DependencyRepository dependencies,
                              ScanRepository scans) {
        this.vulnerabilities = vulnerabilities;
        this.dependencies = dependencies;
        this.scans = scans;
    }

    @Transactional
    public void deleteScan(UUID scanId) {
        vulnerabilities.deleteAllForScan(scanId);
        dependencies.deleteAllForScan(scanId);
        scans.deleteById(scanId);
    }
}

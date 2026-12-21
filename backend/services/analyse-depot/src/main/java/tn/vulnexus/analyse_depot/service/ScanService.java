package tn.vulnexus.analyse_depot.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import static org.springframework.http.HttpStatus.CONFLICT;
import tn.vulnexus.analyse_depot.dto.ExtractedDependency;
import tn.vulnexus.analyse_depot.dto.ExtractionResult;
import tn.vulnexus.analyse_depot.dto.ScanRequest;
import tn.vulnexus.analyse_depot.dto.ScanResponse;
import tn.vulnexus.analyse_depot.entity.DependencyEntity;
import tn.vulnexus.analyse_depot.entity.ProjectEntity;
import tn.vulnexus.analyse_depot.entity.ScanEntity;
import tn.vulnexus.analyse_depot.entity.ScanStatus;
import tn.vulnexus.analyse_depot.exception.ResourceNotFoundException;
import tn.vulnexus.analyse_depot.mapper.ScanMapper;
import tn.vulnexus.analyse_depot.repository.DependencyRepository;
import tn.vulnexus.analyse_depot.repository.ScanRepository;
import tn.vulnexus.analyse_depot.repository.VulnerabilityRepository;
import tn.vulnexus.analyse_depot.security.CurrentUser;
import tn.vulnexus.analyse_depot.security.ScanAccess;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

@Service
public class ScanService {
    private final ScanRepository scanRepository;
    private final DependencyRepository dependencyRepository;
    private final VulnerabilityRepository vulnerabilityRepository;
    private final DependencyExtractionService extractionService;
    private final ScanMapper scanMapper;
    private final ObjectMapper objectMapper;
    private final ProjectService projectService;
    private final ScanCleanupService scanCleanup;

    public ScanService(ScanRepository scanRepository, DependencyRepository dependencyRepository,
                       VulnerabilityRepository vulnerabilityRepository, DependencyExtractionService extractionService,
                       ScanMapper scanMapper, ObjectMapper objectMapper, ProjectService projectService,
                       ScanCleanupService scanCleanup) {
        this.scanRepository = scanRepository;
        this.dependencyRepository = dependencyRepository;
        this.vulnerabilityRepository = vulnerabilityRepository;
        this.extractionService = extractionService;
        this.scanMapper = scanMapper;
        this.objectMapper = objectMapper;
        this.projectService = projectService;
        this.scanCleanup = scanCleanup;
    }

    @Transactional
    public UUID createScan(ScanRequest request, CurrentUser user) {
        ProjectEntity project = null;
        if (request.projectId() != null) {
            // Someone else's project looks exactly like a missing one.
            project = projectService.findForScanning(request.projectId(), user)
                    .orElseThrow(() -> new ResourceNotFoundException("Project " + request.projectId() + " was not found."));
        }

        String filename = request.filename().replace('\\', '/');
        filename = filename.substring(filename.lastIndexOf('/') + 1);
        ExtractionResult extraction = extractionService.extract(filename, request.content());
        if (extraction.dependencies().isEmpty()) {
            throw new tn.vulnexus.analyse_depot.exception.InvalidManifestException("No supported, versioned dependencies were found.");
        }

        ScanEntity scan = new ScanEntity();
        scan.setId(UUID.randomUUID());
        scan.setOwnerId(user.id());
        if (project != null) {
            scan.setProjectId(project.getId());
            scan.setProjectName(request.projectName() != null ? request.projectName() : project.getName());
        } else {
            scan.setProjectName(request.projectName());
        }
        scan.setFilename(filename);
        scan.setScope(request.normalizedScope());
        scan.setStatus(ScanStatus.QUEUED);
        scan.setCreatedAt(Instant.now());
        try {
            scan.setWarningsJson(objectMapper.writeValueAsString(extraction.warnings()));
        } catch (Exception exception) {
            scan.setWarningsJson("[]");
        }
        scanRepository.save(scan);

        List<DependencyEntity> dependencies = extraction.dependencies().stream()
                .map(item -> toEntity(scan, item)).toList();
        dependencyRepository.saveAll(dependencies);
        return scan.getId();
    }

    @Transactional(readOnly = true)
    public ScanResponse getScan(UUID scanId, CurrentUser user) {
        ScanEntity scan = scanRepository.findById(scanId)
                .filter(found -> ScanAccess.canRead(found, user))
                .orElseThrow(() -> new ResourceNotFoundException("Scan " + scanId + " was not found."));
        return scanMapper.toResponse(scan, dependencyRepository.findByScan_IdOrderByIdAsc(scanId),
                vulnerabilityRepository.findRankedByScanId(scanId));
    }

    /** Returns the newest completed scans for a project after ProjectService has enforced read access. */
    @Transactional(readOnly = true)
    public List<ScanResponse> projectAssistantScans(UUID projectId, CurrentUser user) {
        List<ScanEntity> projectScans = projectService.scansOf(projectId, user)
                .orElseThrow(() -> new ResourceNotFoundException("Project " + projectId + " was not found."));
        return projectScans.stream()
                .filter(scan -> scan.getStatus() == ScanStatus.COMPLETED)
                .limit(3)
                .map(scan -> scanMapper.toResponse(scan,
                        dependencyRepository.findByScan_IdOrderByIdAsc(scan.getId()),
                        vulnerabilityRepository.findRankedByScanId(scan.getId())))
                .toList();
    }

    @Transactional
    public void deleteScan(UUID scanId, CurrentUser user) {
        ScanEntity scan = scanRepository.findById(scanId)
                .filter(found -> found.getOwnerId() != null && found.getOwnerId().equals(user.id()))
                .orElseThrow(() -> new ResourceNotFoundException("Scan " + scanId + " was not found."));
        if (scan.getStatus() == ScanStatus.QUEUED || scan.getStatus() == ScanStatus.RUNNING) {
            throw new ResponseStatusException(CONFLICT, "Wait for this scan to finish before deleting it.");
        }
        scanCleanup.deleteScan(scanId);
    }

    private DependencyEntity toEntity(ScanEntity scan, ExtractedDependency extracted) {
        DependencyEntity dependency = new DependencyEntity();
        dependency.setScan(scan);
        dependency.setEcosystem(extracted.ecosystem());
        dependency.setPackageName(extracted.packageName());
        dependency.setVersion(extracted.version());
        dependency.setDirect(extracted.direct());
        dependency.setScope(extracted.scope());
        dependency.setPurl(extracted.purl());
        dependency.setParentKey(extracted.parentKey());
        return dependency;
    }
}

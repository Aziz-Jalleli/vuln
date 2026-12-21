package tn.vulnexus.analyse_depot.service;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tn.vulnexus.analyse_depot.dto.ProjectDtos.CreateProjectRequest;
import tn.vulnexus.analyse_depot.dto.ProjectDtos.UpdateProjectRequest;
import tn.vulnexus.analyse_depot.entity.ProjectEntity;
import tn.vulnexus.analyse_depot.entity.ScanEntity;
import tn.vulnexus.analyse_depot.repository.ProjectRepository;
import tn.vulnexus.analyse_depot.repository.ProjectScanRepository;
import tn.vulnexus.analyse_depot.security.CurrentUser;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import tn.vulnexus.analyse_depot.exception.ResourceNotFoundException;
import org.springframework.web.server.ResponseStatusException;
import static org.springframework.http.HttpStatus.CONFLICT;

@Service
public class ProjectService {
    public static final String READ_ALL = "project:read-all";

    private final ProjectRepository projects;
    private final ProjectScanRepository scans;
    private final ScanCleanupService scanCleanup;

    public ProjectService(ProjectRepository projects, ProjectScanRepository scans, ScanCleanupService scanCleanup) {
        this.projects = projects;
        this.scans = scans;
        this.scanCleanup = scanCleanup;
    }

    public ProjectEntity create(CreateProjectRequest request, CurrentUser user) {
        ProjectEntity project = new ProjectEntity();
        project.setId(UUID.randomUUID());
        project.setOwnerId(user.id());
        project.setName(request.name().trim());
        String description = request.description();
        project.setDescription(description == null || description.isBlank() ? null : description.trim());
        project.setCreatedAt(Instant.now());
        return projects.save(project);
    }

    public List<ProjectEntity> list(CurrentUser user) {
        return user.can(READ_ALL)
                ? projects.findAllByOrderByCreatedAtDesc()
                : projects.findByOwnerIdOrderByCreatedAtDesc(user.id());
    }

    /** Empty when the project does not exist or belongs to someone else (callers answer 404 either way). */
    public Optional<ProjectEntity> find(UUID projectId, CurrentUser user) {
        return projects.findById(projectId).filter(p -> user.can(READ_ALL) || p.getOwnerId().equals(user.id()));
    }

    /** Only the owner may add scans to a project, even with project:read-all. */
    public Optional<ProjectEntity> findForScanning(UUID projectId, CurrentUser user) {
        return projects.findById(projectId).filter(p -> p.getOwnerId().equals(user.id()));
    }

    public Optional<List<ScanEntity>> scansOf(UUID projectId, CurrentUser user) {
        return find(projectId, user).map(p -> scans.findByProjectIdOrderByCreatedAtDesc(p.getId()));
    }

    @Transactional
    public ProjectEntity update(UUID projectId, UpdateProjectRequest request, CurrentUser user) {
        ProjectEntity project = projects.findById(projectId)
                .filter(p -> p.getOwnerId().equals(user.id()))
                .orElseThrow(() -> new ResourceNotFoundException("Project " + projectId + " was not found."));
        project.setName(request.name().trim());
        project.setDescription(request.description() == null || request.description().isBlank() ? null : request.description().trim());
        return projects.save(project);
    }

    /** Deletes a project and its scans; reject active scans so an async worker cannot recreate deleted data. */
    @Transactional
    public void delete(UUID projectId, CurrentUser user) {
        ProjectEntity project = projects.findById(projectId)
                .filter(p -> p.getOwnerId().equals(user.id()))
                .orElseThrow(() -> new ResourceNotFoundException("Project " + projectId + " was not found."));
        List<ScanEntity> projectScans = scans.findByProjectId(projectId);
        if (projectScans.stream().anyMatch(s -> s.getStatus() == tn.vulnexus.analyse_depot.entity.ScanStatus.QUEUED
                || s.getStatus() == tn.vulnexus.analyse_depot.entity.ScanStatus.RUNNING)) {
            throw new ResponseStatusException(CONFLICT, "Wait for active scans to finish before deleting this project.");
        }
        projectScans.forEach(scan -> scanCleanup.deleteScan(scan.getId()));
        projects.delete(project);
    }
}

package tn.vulnexus.analyse_depot.controller;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import tn.vulnexus.analyse_depot.dto.ProjectDtos.CreateProjectRequest;
import tn.vulnexus.analyse_depot.dto.ProjectDtos.ProjectResponse;
import tn.vulnexus.analyse_depot.dto.ProjectDtos.ScanListItem;
import tn.vulnexus.analyse_depot.dto.ProjectDtos.UpdateProjectRequest;
import tn.vulnexus.analyse_depot.dto.ProjectAssistantContext;
import tn.vulnexus.analyse_depot.entity.ProjectEntity;
import tn.vulnexus.analyse_depot.security.CurrentUser;
import tn.vulnexus.analyse_depot.service.ProjectService;
import tn.vulnexus.analyse_depot.service.ScanService;

import java.util.List;
import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/v1/projects")
public class ProjectController {
    private final ProjectService service;
    private final ScanService scans;

    public ProjectController(ProjectService service, ScanService scans) {
        this.service = service;
        this.scans = scans;
    }

    @PostMapping
    public ResponseEntity<ProjectResponse> create(@Valid @RequestBody CreateProjectRequest body, HttpServletRequest request) {
        ProjectEntity created = service.create(body, CurrentUser.of(request));
        return ResponseEntity.status(HttpStatus.CREATED).body(toResponse(created));
    }

    @GetMapping
    public List<ProjectResponse> list(HttpServletRequest request) {
        return service.list(CurrentUser.of(request)).stream().map(ProjectController::toResponse).toList();
    }

    @GetMapping("/{id}")
    public ResponseEntity<?> get(@PathVariable UUID id, HttpServletRequest request) {
        return service.find(id, CurrentUser.of(request))
                .<ResponseEntity<?>>map(p -> ResponseEntity.ok(toResponse(p)))
                .orElseGet(ProjectController::notFound);
    }

    @PutMapping("/{id}")
    public ProjectResponse update(@PathVariable UUID id, @Valid @RequestBody UpdateProjectRequest body, HttpServletRequest request) {
        return toResponse(service.update(id, body, CurrentUser.of(request)));
    }

    @DeleteMapping("/{id}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void delete(@PathVariable UUID id, HttpServletRequest request) {
        service.delete(id, CurrentUser.of(request));
    }

    @GetMapping("/{id}/scans")
    public ResponseEntity<?> scans(@PathVariable UUID id, HttpServletRequest request) {
        return service.scansOf(id, CurrentUser.of(request))
                .<ResponseEntity<?>>map(list -> ResponseEntity.ok(list.stream()
                        .map(s -> new ScanListItem(s.getId(), s.getFilename(), s.getStatus().name(), s.getCreatedAt(), s.getCompletedAt()))
                        .toList()))
                .orElseGet(ProjectController::notFound);
    }

    /** Project evidence for RAG; access is checked with the same ownership/permission rules as project reads. */
    @GetMapping("/{id}/assistant-context")
    public ResponseEntity<?> assistantContext(@PathVariable UUID id, HttpServletRequest request) {
        CurrentUser user = CurrentUser.of(request);
        return service.find(id, user)
                .<ResponseEntity<?>>map(project -> ResponseEntity.ok(new ProjectAssistantContext(
                        project.getId(), project.getOwnerId(), project.getName(), project.getDescription(),
                        scans.projectAssistantScans(id, user))))
                .orElseGet(ProjectController::notFound);
    }

    private static ResponseEntity<?> notFound() {
        return ResponseEntity.status(HttpStatus.NOT_FOUND).body(Map.of("error", "NOT_FOUND", "message", "Project not found."));
    }

    private static ProjectResponse toResponse(ProjectEntity p) {
        return new ProjectResponse(p.getId(), p.getOwnerId(), p.getName(), p.getDescription(), p.getCreatedAt());
    }
}

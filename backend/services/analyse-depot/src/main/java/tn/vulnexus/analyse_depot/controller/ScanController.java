package tn.vulnexus.analyse_depot.controller;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import tn.vulnexus.analyse_depot.dto.ScanAcceptedResponse;
import tn.vulnexus.analyse_depot.dto.ScanRequest;
import tn.vulnexus.analyse_depot.dto.ScanResponse;
import tn.vulnexus.analyse_depot.exception.InvalidManifestException;
import tn.vulnexus.analyse_depot.security.CurrentUser;
import tn.vulnexus.analyse_depot.service.ScanOrchestrationService;
import tn.vulnexus.analyse_depot.service.ScanService;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Set;
import java.util.UUID;

@RestController
@RequestMapping("/v1/scans")
public class ScanController {
    private final ScanService scanService;
    private final ScanOrchestrationService orchestrationService;

    public ScanController(ScanService scanService, ScanOrchestrationService orchestrationService) {
        this.scanService = scanService;
        this.orchestrationService = orchestrationService;
    }

    @PostMapping(consumes = MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<ScanAcceptedResponse> create(@Valid @RequestBody ScanRequest request, HttpServletRequest http) {
        return submit(request, CurrentUser.of(http));
    }

    @PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ResponseEntity<ScanAcceptedResponse> upload(
            @RequestPart("file") MultipartFile file,
            @RequestParam(name = "projectName", required = false) String projectName,
            @RequestParam(name = "scope", required = false) String scope,
            @RequestParam(name = "projectId", required = false) UUID projectId,
            HttpServletRequest http) {
        if (file == null || file.isEmpty()) {
            throw new InvalidManifestException("Select a non-empty manifest file in the 'file' form field.");
        }
        String filename = file.getOriginalFilename();
        if (filename == null || filename.isBlank() || filename.length() > 255) {
            throw new InvalidManifestException("The uploaded file must have a filename of at most 255 characters.");
        }
        if (projectName != null && projectName.length() > 200) {
            throw new InvalidManifestException("projectName must be at most 200 characters.");
        }
        String requestedScope = scope == null || scope.isBlank() ? "production" : scope;
        if (!Set.of("production", "development").contains(requestedScope)) {
            throw new InvalidManifestException("scope must be 'production' or 'development'.");
        }
        try {
            String content = new String(file.getBytes(), StandardCharsets.UTF_8);
            if (content.startsWith("\uFEFF")) content = content.substring(1);
            return submit(new ScanRequest(filename, content, projectName, requestedScope, projectId), CurrentUser.of(http));
        } catch (IOException exception) {
            throw new InvalidManifestException("Unable to read the uploaded manifest.", exception);
        }
    }

    private ResponseEntity<ScanAcceptedResponse> submit(ScanRequest request, CurrentUser user) {
        UUID scanId = scanService.createScan(request, user);
        orchestrationService.runScan(scanId);
        return ResponseEntity.status(HttpStatus.ACCEPTED)
                .body(new ScanAcceptedResponse(scanId, "QUEUED", "/v1/scans/" + scanId));
    }

    @GetMapping("/{scanId}")
    public ScanResponse get(@PathVariable UUID scanId, HttpServletRequest http) {
        return scanService.getScan(scanId, CurrentUser.of(http));
    }

    @DeleteMapping("/{scanId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void delete(@PathVariable UUID scanId, HttpServletRequest http) {
        scanService.deleteScan(scanId, CurrentUser.of(http));
    }
}

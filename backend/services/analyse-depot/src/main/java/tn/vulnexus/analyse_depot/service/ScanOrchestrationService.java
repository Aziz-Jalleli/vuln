package tn.vulnexus.analyse_depot.service;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.web.client.RestClient;
import tn.vulnexus.analyse_depot.entity.DependencyEntity;
import tn.vulnexus.analyse_depot.entity.ScanEntity;
import tn.vulnexus.analyse_depot.entity.ScanStatus;
import tn.vulnexus.analyse_depot.entity.VulnerabilityEntity;
import tn.vulnexus.analyse_depot.repository.DependencyRepository;
import tn.vulnexus.analyse_depot.repository.ScanRepository;
import tn.vulnexus.analyse_depot.repository.VulnerabilityRepository;

import java.net.URI;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

@Service
public class ScanOrchestrationService {
    private final ScanRepository scanRepository;
    private final DependencyRepository dependencyRepository;
    private final VulnerabilityRepository vulnerabilityRepository;
    private final RestClient aiClient;
    private final RestClient vulnerabilityClient;
    private final RestClient externalClient;
    private final ObjectMapper objectMapper;
    private final String githubToken = System.getenv().getOrDefault("GITHUB_TOKEN", "").trim();
    private static final int MAX_GITHUB_REPOSITORIES_PER_SCAN = 100;
    private static final String GITHUB_ACTIVITY_QUERY = """
            query($owner: String!, $name: String!, $since: GitTimestamp!, $recentSince: GitTimestamp!,
                  $priorSince: GitTimestamp!, $until: GitTimestamp!, $opened: String!,
                  $closed: String!, $merged: String!, $openedRecent: String!, $openedPrior: String!,
                  $closedRecent: String!, $closedPrior: String!, $mergedRecent: String!, $mergedPrior: String!) {
              repository(owner: $owner, name: $name) {
                defaultBranchRef { target { ... on Commit {
                  recentCommits: history(since: $since, until: $until, first: 1) { totalCount }
                  recentHalfCommits: history(since: $recentSince, until: $until, first: 1) { totalCount }
                  priorHalfCommits: history(since: $priorSince, until: $recentSince, first: 1) { totalCount }
                  latestCommit: history(until: $until, first: 1) { edges { node { committedDate } } }
                } } }
              }
              openedIssues: search(query: $opened, type: ISSUE) { issueCount }
              closedIssues: search(query: $closed, type: ISSUE) { issueCount }
              mergedPullRequests: search(query: $merged, type: ISSUE) { issueCount }
              openedIssuesRecent: search(query: $openedRecent, type: ISSUE) { issueCount }
              openedIssuesPrior: search(query: $openedPrior, type: ISSUE) { issueCount }
              closedIssuesRecent: search(query: $closedRecent, type: ISSUE) { issueCount }
              closedIssuesPrior: search(query: $closedPrior, type: ISSUE) { issueCount }
              mergedPullRequestsRecent: search(query: $mergedRecent, type: ISSUE) { issueCount }
              mergedPullRequestsPrior: search(query: $mergedPrior, type: ISSUE) { issueCount }
            }
            """;

    public ScanOrchestrationService(ScanRepository scanRepository, DependencyRepository dependencyRepository,
                                    VulnerabilityRepository vulnerabilityRepository,
                                    @Qualifier("aiRestClient") RestClient aiRestClient,
                                    @Qualifier("vulnerabilityRestClient") RestClient vulnerabilityRestClient,
                                    @Qualifier("externalRestClient") RestClient externalRestClient,
                                    ObjectMapper objectMapper) {
        this.scanRepository = scanRepository;
        this.dependencyRepository = dependencyRepository;
        this.vulnerabilityRepository = vulnerabilityRepository;
        this.aiClient = aiRestClient;
        this.vulnerabilityClient = vulnerabilityRestClient;
        this.externalClient = externalRestClient;
        this.objectMapper = objectMapper;
    }

    @Async("taskExecutor")
    public void runScan(UUID scanId) {
        ScanEntity scan = scanRepository.findById(scanId).orElse(null);
        if (scan == null) return;
        scan.setStatus(ScanStatus.RUNNING);
        scanRepository.save(scan);
        List<String> warnings = readWarnings(scan.getWarningsJson());
        try {
            List<DependencyEntity> dependencies = dependencyRepository.findByScan_IdOrderByIdAsc(scanId);
            Map<Long, JsonNode> contexts = new HashMap<>();
            for (DependencyEntity dependency : dependencies) {
                try {
                    JsonNode context = aiClient.post().uri("/v1/package-context")
                            .body(Map.of("ecosystem", dependency.getEcosystem(), "package", dependency.getPackageName(),
                                    "version", dependency.getVersion()))
                            .retrieve().body(JsonNode.class);
                    if (context != null) {
                        dependency.setPackageContextJson(objectMapper.writeValueAsString(context));
                        for (JsonNode warning : context.path("warnings")) {
                            warnings.add(dependency.getPackageName() + "@" + dependency.getVersion() + ": " + warning.asText());
                        }
                    }
                } catch (Exception exception) {
                    warnings.add("Package metadata unavailable for " + dependency.getPackageName() + "@" + dependency.getVersion() + ".");
                }
                try {
                    JsonNode advisoryResponse = vulnerabilityClient.post().uri("/v1/vulnerabilities/query")
                            .body(Map.of("ecosystem", dependency.getEcosystem(), "package", dependency.getPackageName(),
                                    "version", dependency.getVersion()))
                            .retrieve().body(JsonNode.class);
                    if (advisoryResponse != null) {
                        contexts.put(dependency.getId(), advisoryResponse);
                        for (JsonNode warning : advisoryResponse.path("warnings")) {
                            warnings.add(dependency.getPackageName() + "@" + dependency.getVersion() + ": " + warning.asText());
                        }
                    }
                } catch (Exception exception) {
                    warnings.add("Vulnerability lookup unavailable for " + dependency.getPackageName() + "@" + dependency.getVersion() + ".");
                }
            }
            dependencyRepository.saveAll(dependencies);

            Map<String, JsonNode> maintenance = predictMaintenance(dependencies, warnings);
            for (DependencyEntity dependency : dependencies) {
                JsonNode prediction = maintenance.get(maintenanceKey(dependency.getEcosystem(), dependency.getPackageName()));
                if (prediction != null) {
                    dependency.setMaintenanceRisk(prediction.path("level").asText(null));
                    JsonNode scores = prediction.hasNonNull("class_scores")
                            ? prediction.path("class_scores") : prediction.path("probabilities");
                    dependency.setMaintenanceRiskScoresJson(scores.isObject() ? scores.toString() : null);
                    for (JsonNode warning : prediction.path("warnings")) {
                        warnings.add(dependency.getPackageName() + ": " + warning.asText());
                    }
                    attachConfidence(dependency, prediction);
                }
            }
            dependencyRepository.saveAll(dependencies);

            List<VulnerabilityEntity> findings = new ArrayList<>();
            for (DependencyEntity dependency : dependencies) {
                JsonNode context = contexts.get(dependency.getId());
                if (context == null || !context.path("vulnerabilities").isArray()) continue;
                for (JsonNode vulnerability : context.path("vulnerabilities")) {
                    findings.add(scoreFinding(scan, dependency, vulnerability));
                }
            }
            vulnerabilityRepository.saveAll(findings);
            scan.setWarningsJson(objectMapper.writeValueAsString(warnings));
            scan.setStatus(ScanStatus.COMPLETED);
        } catch (Exception exception) {
            scan.setStatus(ScanStatus.FAILED);
            scan.setErrorMessage(exception.getClass().getSimpleName() + ": " + safeMessage(exception));
            warnings.add("Scan stopped because an internal processing error occurred.");
            try { scan.setWarningsJson(objectMapper.writeValueAsString(warnings)); }
            catch (Exception ignored) { scan.setWarningsJson("[]"); }
        } finally {
            scan.setCompletedAt(Instant.now());
            scanRepository.save(scan);
        }
    }

    /** Stores the v2 confidence fields under "maintenance_confidence" in the dependency's packageContext JSON. */
    private void attachConfidence(DependencyEntity dependency, JsonNode prediction) {
        if (!prediction.hasNonNull("decision_confidence") && !prediction.hasNonNull("reliability")) return;
        try {
            String existing = dependency.getPackageContextJson();
            JsonNode parsed = existing == null || existing.isBlank() ? null : objectMapper.readTree(existing);
            com.fasterxml.jackson.databind.node.ObjectNode context = parsed != null && parsed.isObject()
                    ? (com.fasterxml.jackson.databind.node.ObjectNode) parsed : objectMapper.createObjectNode();
            com.fasterxml.jackson.databind.node.ObjectNode confidence = objectMapper.createObjectNode();
            for (String field : List.of("stop_probability", "decision_confidence", "prediction_set", "reliability",
                    "reliability_reasons", "model_version")) {
                if (prediction.has(field) && !prediction.get(field).isNull()) confidence.set(field, prediction.get(field));
            }
            context.set("maintenance_confidence", confidence);
            dependency.setPackageContextJson(objectMapper.writeValueAsString(context));
        } catch (Exception ignored) {
            // confidence is optional: never fail a scan because of it
        }
    }

    private Map<String, JsonNode> predictMaintenance(List<DependencyEntity> dependencies, List<String> warnings) {
        Map<String, JsonNode> predictions = new LinkedHashMap<>();
        Map<String, Map<String, Object>> requests = new LinkedHashMap<>();
        Map<String, Map<String, Object>> githubCache = new HashMap<>();
        boolean githubUnavailableWarningAdded = false;
        for (DependencyEntity dependency : dependencies) {
            String ecosystem = dependency.getEcosystem();
            boolean npm = ecosystem.equalsIgnoreCase("npm");
            boolean maven = ecosystem.equalsIgnoreCase("Maven");
            if (!npm && !maven) continue;
            String packageName = dependency.getPackageName();
            String key = maintenanceKey(ecosystem, packageName);
            if (requests.containsKey(key)) continue;
            try {
                JsonNode metadata = npm ? npmMetadata(packageName) : null;
                List<Map<String, String>> releases = npm ? releases(metadata) : mavenReleases(packageName);
                if (releases.isEmpty()) {
                    warnings.add(ecosystem + " release history unavailable for " + packageName + "; maintenance prediction skipped.");
                    continue;
                }
                boolean deprecated = false;
                if (npm) {
                    JsonNode latest = metadata.path("versions").path(metadata.path("dist-tags").path("latest").asText());
                    deprecated = metadata.path("deprecated").isTextual() || latest.path("deprecated").isTextual();
                }
                Map<String, Object> request = new LinkedHashMap<>();
                request.put("ecosystem", npm ? "npm" : "Maven");
                request.put("package", packageName);
                request.put("releases", releases);
                request.put("deprecated", deprecated);
                if (githubToken.isBlank()) {
                    if (!githubUnavailableWarningAdded) {
                        warnings.add("GITHUB_TOKEN is not configured; scans use release-history-only maintenance profiles.");
                        githubUnavailableWarningAdded = true;
                    }
                } else {
                    String repository = npm ? npmGithubRepository(metadata) : mavenGithubRepository(packageName, releases);
                    if (repository != null && !repository.isBlank()) {
                        Map<String, Object> activity = githubCache.get(repository);
                        if (activity == null && !githubCache.containsKey(repository)
                                && githubCache.size() < MAX_GITHUB_REPOSITORIES_PER_SCAN) {
                            activity = githubActivity(repository);
                            githubCache.put(repository, activity);
                        }
                        if (activity != null && !activity.isEmpty()) {
                            request.putAll(activity);
                        } else if (!githubUnavailableWarningAdded) {
                            warnings.add("GitHub activity was unavailable for some packages; release-only profiles will be used for them.");
                            githubUnavailableWarningAdded = true;
                        }
                    }
                }
                requests.put(key, request);
            } catch (Exception exception) {
                warnings.add(ecosystem + " release history unavailable for " + packageName + "; maintenance prediction skipped.");
            }
        }
        List<Map<String, Object>> batch = new ArrayList<>(requests.values());
        for (int offset = 0; offset < batch.size(); offset += 500) {
            try {
                JsonNode response = aiClient.post().uri("/v1/maintenance-risk/batch")
                        .body(Map.of("items", batch.subList(offset, Math.min(offset + 500, batch.size()))))
                        .retrieve().body(JsonNode.class);
                if (response == null) continue;
                for (JsonNode result : response.path("results")) {
                    predictions.put(maintenanceKey(result.path("ecosystem").asText(),
                            result.path("package").asText()), result);
                }
            } catch (Exception exception) {
                warnings.add("Maintenance prediction batch failed; vulnerability scoring will continue without it.");
            }
        }
        return predictions;
    }

    private JsonNode npmMetadata(String packageName) {
        String encoded = URLEncoder.encode(packageName, StandardCharsets.UTF_8).replace("+", "%20");
        return externalClient.get().uri(URI.create("https://registry.npmjs.org/" + encoded))
                .retrieve().body(JsonNode.class);
    }

    private String npmGithubRepository(JsonNode metadata) {
        JsonNode repository = metadata.path("repository");
        String url = repository.isTextual() ? repository.asText() : repository.path("url").asText();
        return githubRepository(url);
    }

    private String mavenGithubRepository(String coordinate, List<Map<String, String>> releases) {
        int separator = coordinate.indexOf(':');
        if (separator <= 0 || separator == coordinate.length() - 1) return null;
        String group = coordinate.substring(0, separator);
        String artifact = coordinate.substring(separator + 1);
        if (!group.matches("[A-Za-z0-9_.-]+") || !artifact.matches("[A-Za-z0-9_.-]+")) return null;
        String latestVersion = releases.stream()
                .max(java.util.Comparator.comparing(item -> item.getOrDefault("published_at", "")))
                .map(item -> item.get("version")).orElse(null);
        if (latestVersion == null || !latestVersion.matches("[A-Za-z0-9_.+~-]+")) return null;
        String path = group.replace('.', '/') + "/" + artifact + "/" + latestVersion + "/"
                + artifact + "-" + latestVersion + ".pom";
        try {
            String pom = externalClient.get().uri(URI.create("https://repo.maven.apache.org/maven2/" + path))
                    .retrieve().body(String.class);
            if (pom == null) return null;
            Matcher scm = Pattern.compile("<scm\\b[^>]*>(.*?)</scm>", Pattern.CASE_INSENSITIVE | Pattern.DOTALL)
                    .matcher(pom);
            if (!scm.find()) return null;
            Matcher url = Pattern.compile("<(?:url|connection)\\b[^>]*>(.*?)</(?:url|connection)>",
                    Pattern.CASE_INSENSITIVE | Pattern.DOTALL).matcher(scm.group(1));
            while (url.find()) {
                String repository = githubRepository(url.group(1).replace("&amp;", "&").trim());
                if (repository != null) return repository;
            }
        } catch (Exception ignored) { }
        return null;
    }

    private String githubRepository(String value) {
        if (value == null || value.isBlank()) return null;
        Matcher matcher = Pattern.compile("github\\.com[:/]([^/#?\\s<>]+/[^/#?\\s<>]+)",
                Pattern.CASE_INSENSITIVE).matcher(value.replace("\\", "").trim());
        if (!matcher.find()) return null;
        String repo = matcher.group(1).replaceFirst("\\.git$", "");
        return repo.matches("[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+") ? repo : null;
    }

    private Map<String, Object> githubActivity(String repository) {
        if (githubToken.isBlank()) return Map.of();
        String[] parts = repository.split("/", 2);
        if (parts.length != 2) return Map.of();
        Instant until = Instant.now().truncatedTo(java.time.temporal.ChronoUnit.SECONDS);
        LocalDate end = until.atZone(ZoneOffset.UTC).toLocalDate();
        LocalDate start = end.minusDays(364);
        String startDay = start.format(DateTimeFormatter.ISO_LOCAL_DATE);
        String endDay = end.format(DateTimeFormatter.ISO_LOCAL_DATE);
        Map<String, Object> variables = new LinkedHashMap<>();
        variables.put("owner", parts[0]);
        variables.put("name", parts[1]);
        variables.put("since", start.atStartOfDay().atOffset(ZoneOffset.UTC).toInstant().toString());
        LocalDate recentStart = end.minusDays(182);
        LocalDate priorStart = end.minusDays(364);
        variables.put("recentSince", recentStart.atStartOfDay().atOffset(ZoneOffset.UTC).toInstant().toString());
        variables.put("priorSince", priorStart.atStartOfDay().atOffset(ZoneOffset.UTC).toInstant().toString());
        variables.put("until", until.toString());
        variables.put("opened", "repo:" + repository + " is:issue created:" + startDay + ".." + endDay);
        variables.put("closed", "repo:" + repository + " is:issue closed:" + startDay + ".." + endDay);
        variables.put("merged", "repo:" + repository + " is:pr is:merged merged:" + startDay + ".." + endDay);
        String recentDay = recentStart.format(DateTimeFormatter.ISO_LOCAL_DATE);
        String priorDay = priorStart.format(DateTimeFormatter.ISO_LOCAL_DATE);
        variables.put("openedRecent", "repo:" + repository + " is:issue created:" + recentDay + ".." + endDay);
        variables.put("openedPrior", "repo:" + repository + " is:issue created:" + priorDay + ".." + recentDay);
        variables.put("closedRecent", "repo:" + repository + " is:issue closed:" + recentDay + ".." + endDay);
        variables.put("closedPrior", "repo:" + repository + " is:issue closed:" + priorDay + ".." + recentDay);
        variables.put("mergedRecent", "repo:" + repository + " is:pr is:merged merged:" + recentDay + ".." + endDay);
        variables.put("mergedPrior", "repo:" + repository + " is:pr is:merged merged:" + priorDay + ".." + recentDay);
        try {
            JsonNode payload = externalClient.post().uri(URI.create("https://api.github.com/graphql"))
                    .header("Authorization", "Bearer " + githubToken)
                    .header("Accept", "application/vnd.github+json")
                    .header("User-Agent", "Vulnexus-maintenance-prediction")
                    .body(Map.of("query", GITHUB_ACTIVITY_QUERY, "variables", variables))
                    .retrieve().body(JsonNode.class);
            JsonNode repositoryNode = payload == null ? null : payload.path("data").path("repository");
            if (repositoryNode == null || repositoryNode.isMissingNode() || !repositoryNode.hasNonNull("defaultBranchRef")
                    || payload.path("errors").isArray()) return Map.of();
            JsonNode target = repositoryNode.path("defaultBranchRef").path("target");
            JsonNode recent = target.path("recentCommits");
            JsonNode opened = payload.path("data").path("openedIssues");
            JsonNode closed = payload.path("data").path("closedIssues");
            JsonNode merged = payload.path("data").path("mergedPullRequests");
            JsonNode recentCommits = target.path("recentHalfCommits");
            JsonNode priorCommits = target.path("priorHalfCommits");
            JsonNode latestEdges = target.path("latestCommit").path("edges");
            if (!recent.hasNonNull("totalCount") || !opened.hasNonNull("issueCount")
                    || !closed.hasNonNull("issueCount") || !merged.hasNonNull("issueCount")) return Map.of();
            double daysSinceLastCommit = Double.NaN;
            if (latestEdges.isArray() && !latestEdges.isEmpty()) {
                Instant committed = Instant.parse(latestEdges.get(0).path("node").path("committedDate").asText());
                daysSinceLastCommit = Math.max(0.0, Duration.between(committed, until).toSeconds() / 86400.0);
            }
            Map<String, Object> result = new LinkedHashMap<>();
            result.put("github_commits_12m", recent.path("totalCount").asInt());
            if (!Double.isNaN(daysSinceLastCommit)) result.put("github_days_since_last_commit", daysSinceLastCommit);
            result.put("github_issues_opened_12m", opened.path("issueCount").asInt());
            result.put("github_issues_closed_12m", closed.path("issueCount").asInt());
            result.put("github_prs_merged_12m", merged.path("issueCount").asInt());
            result.put("github_commits_recent_6m", recentCommits.path("totalCount").asInt());
            result.put("github_commits_prior_6m", priorCommits.path("totalCount").asInt());
            result.put("github_issues_opened_recent_6m", payload.path("data").path("openedIssuesRecent").path("issueCount").asInt());
            result.put("github_issues_opened_prior_6m", payload.path("data").path("openedIssuesPrior").path("issueCount").asInt());
            result.put("github_issues_closed_recent_6m", payload.path("data").path("closedIssuesRecent").path("issueCount").asInt());
            result.put("github_issues_closed_prior_6m", payload.path("data").path("closedIssuesPrior").path("issueCount").asInt());
            result.put("github_prs_merged_recent_6m", payload.path("data").path("mergedPullRequestsRecent").path("issueCount").asInt());
            result.put("github_prs_merged_prior_6m", payload.path("data").path("mergedPullRequestsPrior").path("issueCount").asInt());
            return result;
        } catch (Exception ignored) {
            return Map.of();
        }
    }

    private List<Map<String, String>> mavenReleases(String coordinate) {
        int separator = coordinate.indexOf(':');
        if (separator <= 0 || separator == coordinate.length() - 1) return List.of();
        String group = coordinate.substring(0, separator);
        String artifact = coordinate.substring(separator + 1);
        List<Map<String, String>> releases = new ArrayList<>();
        int start = 0;
        int total = Integer.MAX_VALUE;
        while (start < total && releases.size() < 20_000) {
            int pageStart = start;
            JsonNode payload = externalClient.get().uri(uriBuilder -> uriBuilder
                            .scheme("https").host("search.maven.org").path("/solrsearch/select")
                            .queryParam("q", "g:" + group + " AND a:" + artifact)
                            .queryParam("core", "gav").queryParam("rows", 200).queryParam("start", pageStart)
                            .queryParam("wt", "json").build())
                    .retrieve().body(JsonNode.class);
            JsonNode response = payload == null ? null : payload.path("response");
            if (response == null || !response.path("docs").isArray()) break;
            total = response.path("numFound").asInt(0);
            int count = 0;
            for (JsonNode release : response.path("docs")) {
                String version = release.path("v").asText();
                long timestamp = release.path("timestamp").asLong(0);
                if (!version.isBlank() && timestamp > 0) {
                    releases.add(Map.of("version", version, "published_at", Instant.ofEpochMilli(timestamp).toString()));
                }
                count++;
            }
            if (count == 0) break;
            start += count;
        }
        return releases;
    }

    private String maintenanceKey(String ecosystem, String packageName) {
        return ecosystem.toLowerCase(Locale.ROOT) + "|" + packageName.toLowerCase(Locale.ROOT);
    }

    private List<Map<String, String>> releases(JsonNode metadata) {
        JsonNode versions = metadata.path("versions");
        JsonNode time = metadata.path("time");
        List<Map<String, String>> releases = new ArrayList<>();
        if (!versions.isObject() || !time.isObject()) return releases;
        Iterator<String> names = versions.fieldNames();
        while (names.hasNext()) {
            String version = names.next();
            JsonNode published = time.path(version);
            if (published.isTextual()) releases.add(Map.of("version", version, "published_at", published.asText()));
        }
        if (releases.size() > 20_000) return releases.subList(releases.size() - 20_000, releases.size());
        return releases;
    }

    private VulnerabilityEntity scoreFinding(ScanEntity scan, DependencyEntity dependency, JsonNode vulnerability) {
        String vulnerabilityId = vulnerability.path("id").asText();
        if (vulnerabilityId.isBlank()) vulnerabilityId = vulnerability.path("aliases").path(0).asText("unknown");
        double cvss = cvssScore(vulnerability);
        Map<String, Object> request = new LinkedHashMap<>();
        request.put("vulnerability_id", vulnerabilityId);
        request.put("cvss", cvss);
        request.put("known_exploited", vulnerability.path("database_specific").path("known_exploited").asBoolean(false));
        request.put("scope", dependency.getScope().equals("development") ? "development" : scan.getScope());
        request.put("relation", dependency.isDirect() ? "direct" : "transitive");
        request.put("maintenance_risk", dependency.getMaintenanceRisk());

        JsonNode risk = null;
        String warning = null;
        try {
            risk = aiClient.post().uri("/v1/risk-score").body(request).retrieve().body(JsonNode.class);
            if (cvss == 0) warning = "No numeric or CVSS v3 severity was published; risk score uses CVSS 0.";
        } catch (Exception exception) {
            warning = "Risk score unavailable from the AI service.";
        }
        VulnerabilityEntity finding = new VulnerabilityEntity();
        finding.setScan(scan);
        finding.setDependency(dependency);
        finding.setVulnerabilityId(vulnerabilityId);
        finding.setVulnerabilityJson(vulnerability.toString());
        finding.setRiskJson(risk == null ? null : risk.toString());
        finding.setScore(risk != null && risk.hasNonNull("score") ? risk.path("score").asInt() : null);
        finding.setPriority(risk != null ? risk.path("priority").asText(null) : null);
        finding.setWarning(warning);
        return finding;
    }

    private double cvssScore(JsonNode vulnerability) {
        JsonNode database = vulnerability.path("database_specific");
        for (String key : List.of("cvss", "cvss_score", "severity")) {
            JsonNode value = database.path(key);
            if (value.isNumber()) return Math.max(0, Math.min(10, value.asDouble()));
            if (value.isTextual()) {
                try { return Math.max(0, Math.min(10, Double.parseDouble(value.asText()))); }
                catch (NumberFormatException ignored) { }
            }
        }
        for (JsonNode item : vulnerability.path("severity")) {
            String vector = item.path("score").asText();
            if (vector.startsWith("CVSS:3")) {
                double score = calculateCvss3(vector);
                if (score >= 0) return score;
            }
        }
        return 0;
    }

    private double calculateCvss3(String vector) {
        try {
            Map<String, String> metrics = new HashMap<>();
            for (String token : vector.substring(vector.indexOf('/') + 1).split("/")) {
                String[] pair = token.split(":", 2);
                if (pair.length == 2) metrics.put(pair[0], pair[1]);
            }
            double av = switch (metrics.get("AV")) { case "N" -> .85; case "A" -> .62; case "L" -> .55; case "P" -> .2; default -> -1; };
            double ac = switch (metrics.get("AC")) { case "L" -> .77; case "H" -> .44; default -> -1; };
            double ui = switch (metrics.get("UI")) { case "N" -> .85; case "R" -> .62; default -> -1; };
            String scope = metrics.get("S");
            double pr = switch (metrics.get("PR")) {
                case "N" -> .85;
                case "L" -> "C".equals(scope) ? .68 : .62;
                case "H" -> "C".equals(scope) ? .5 : .27;
                default -> -1;
            };
            double c = impactMetric(metrics.get("C"));
            double i = impactMetric(metrics.get("I"));
            double a = impactMetric(metrics.get("A"));
            if (av < 0 || ac < 0 || ui < 0 || pr < 0 || c < 0 || i < 0 || a < 0 || scope == null) return -1;
            double exploitability = 8.22 * av * ac * pr * ui;
            double isc = 1 - (1 - c) * (1 - i) * (1 - a);
            double impact = scope.equals("C")
                    ? 7.52 * (isc - .029) - 3.25 * Math.pow(isc - .02, 15)
                    : 6.42 * isc;
            if (impact <= 0) return 0;
            double base = scope.equals("C")
                    ? Math.min(1.08 * (impact + exploitability), 10)
                    : Math.min(impact + exploitability, 10);
            return Math.ceil(base * 10 - 1e-9) / 10.0;
        } catch (RuntimeException exception) {
            return -1;
        }
    }

    private double impactMetric(String value) {
        return switch (value) { case "H" -> .56; case "L" -> .22; case "N" -> 0; default -> -1; };
    }

    private List<String> readWarnings(String json) {
        try { return objectMapper.readValue(json, new TypeReference<>() {}); }
        catch (Exception exception) { return new ArrayList<>(); }
    }

    private String safeMessage(Exception exception) {
        String message = exception.getMessage();
        return message == null ? "processing failed" : message.substring(0, Math.min(message.length(), 500));
    }
}
package tn.vulnexus.analyse_depot.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Service;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.Node;
import org.w3c.dom.NodeList;
import org.xml.sax.InputSource;
import tn.vulnexus.analyse_depot.dto.ExtractedDependency;
import tn.vulnexus.analyse_depot.dto.ExtractionResult;
import tn.vulnexus.analyse_depot.exception.InvalidManifestException;

import javax.xml.XMLConstants;
import javax.xml.parsers.DocumentBuilderFactory;
import java.io.StringReader;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

@Service
public class DependencyExtractionService {
    private static final Pattern PROPERTY = Pattern.compile("\\$\\{([^}]+)}");
    private final ObjectMapper objectMapper;

    public DependencyExtractionService(ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
    }

    public ExtractionResult extract(String filename, String content) {
        String name = filename.replace('\\', '/');
        name = name.substring(name.lastIndexOf('/') + 1).toLowerCase(Locale.ROOT);
        if (name.equals("pom.xml") || name.endsWith(".pom")) return parsePom(content);
        if (name.equals("package-lock.json")) return parsePackageLock(content);
        if (name.equals("package.json")) return parsePackageJson(content);
        if (name.endsWith(".cdx.json") || name.endsWith(".cdx") || name.contains("sbom")) return parseCycloneDx(content);
        if (name.endsWith(".json")) {
            JsonNode root = readJson(content);
            if (root.path("bomFormat").asText().equalsIgnoreCase("CycloneDX")) return parseCycloneDx(content);
        }
        throw new InvalidManifestException("Supported inputs: pom.xml, package-lock.json, package.json, and CycloneDX JSON SBOM.");
    }

    private ExtractionResult parsePackageJson(String content) {
        JsonNode root = readJson(content);
        List<ExtractedDependency> dependencies = new ArrayList<>();
        addDeclared(root, "dependencies", "production", dependencies);
        addDeclared(root, "devDependencies", "development", dependencies);
        addDeclared(root, "optionalDependencies", "production", dependencies);
        addDeclared(root, "peerDependencies", "production", dependencies);
        return result(dependencies, List.of("package.json declares direct dependencies only; use package-lock.json for resolved transitive versions."));
    }

    private void addDeclared(JsonNode root, String field, String scope, List<ExtractedDependency> target) {
        JsonNode values = root.path(field);
        if (!values.isObject()) return;
        values.fields().forEachRemaining(entry -> {
            if (entry.getValue().isTextual() && !entry.getValue().asText().isBlank()) {
                target.add(new ExtractedDependency("npm", entry.getKey(), entry.getValue().asText(), true, scope, null, null));
            }
        });
    }

    private ExtractionResult parsePackageLock(String content) {
        JsonNode root = readJson(content);
        List<ExtractedDependency> dependencies = new ArrayList<>();
        JsonNode packages = root.path("packages");
        if (packages.isObject()) {
            JsonNode rootPackage = packages.path("");
            Set<String> directNames = new HashSet<>();
            Map<String, String> scopes = new HashMap<>();
            addRootNames(rootPackage, "dependencies", "production", directNames, scopes);
            addRootNames(rootPackage, "devDependencies", "development", directNames, scopes);
            addRootNames(rootPackage, "optionalDependencies", "production", directNames, scopes);
            addRootNames(rootPackage, "peerDependencies", "production", directNames, scopes);
            // npm hoists packages to the root node_modules directory. Resolve declared
            // dependencies against the installed paths to find their actual parents.
            Map<String, String> parents = new HashMap<>();
            packages.fields().forEachRemaining(entry -> {
                String parentPath = entry.getKey();
                if (parentPath.isBlank() || !entry.getValue().isObject()) return;
                String parentKey = lockPackageKey(parentPath, entry.getValue());
                if (parentKey == null) return;
                for (String field : List.of("dependencies", "optionalDependencies", "peerDependencies")) {
                    JsonNode declared = entry.getValue().path(field);
                    if (!declared.isObject()) continue;
                    declared.fieldNames().forEachRemaining(name -> {
                        String basePath = parentPath;
                        while (true) {
                            String candidate = (basePath.isEmpty() ? "" : basePath + "/") + "node_modules/" + name;
                            if (packages.has(candidate)) {
                                if (!candidate.equals(parentPath)) parents.putIfAbsent(candidate, parentKey);
                                break;
                            }
                            if (basePath.isEmpty()) break;
                            String next = parentNodeModulesPath(basePath);
                            basePath = next == null ? "" : next;
                        }
                    });
                }
            });
            packages.fields().forEachRemaining(entry -> {
                String path = entry.getKey();
                JsonNode value = entry.getValue();
                if (path.isBlank() || !value.isObject() || value.path("link").asBoolean(false)) return;
                String packageName = value.path("name").asText(guessNpmName(path));
                String version = value.path("version").asText();
                if (packageName.isBlank() || version.isBlank()) return;
                boolean direct = path.equals("node_modules/" + packageName) && directNames.contains(packageName);
                String scope = scopes.getOrDefault(packageName, value.path("dev").asBoolean(false) ? "development" : "production");
                String parentPath = parentNodeModulesPath(path);
                String parentKey = direct ? null : (parentPath == null ? parents.get(path) : lockPackageKey(parentPath, packages.path(parentPath)));
                dependencies.add(new ExtractedDependency("npm", packageName, version, direct, scope,
                        "pkg:npm/" + packageName + "@" + version, parentKey));
            });
        } else {
            collectV1(root.path("dependencies"), true, "production", dependencies);
        }
        if (dependencies.isEmpty()) throw new InvalidManifestException("No resolved npm package versions were found in this lockfile.");
        return result(dependencies, List.of());
    }

    private void addRootNames(JsonNode root, String field, String scope, Set<String> names, Map<String, String> scopes) {
        JsonNode values = root.path(field);
        if (!values.isObject()) return;
        values.fieldNames().forEachRemaining(name -> { names.add(name); scopes.put(name, scope); });
    }

    private void collectV1(JsonNode items, boolean direct, String parentScope, List<ExtractedDependency> target) {
        if (!items.isObject()) return;
        items.fields().forEachRemaining(entry -> {
            JsonNode packageNode = entry.getValue();
            if (!packageNode.isObject()) return;
            String version = packageNode.path("version").asText();
            String scope = packageNode.path("dev").asBoolean(false) ? "development" : parentScope;
            if (!version.isBlank()) target.add(new ExtractedDependency("npm", entry.getKey(), version, direct, scope,
                    "pkg:npm/" + entry.getKey() + "@" + version, null));
            collectV1(packageNode.path("dependencies"), false, scope, target);
        });
    }

    private String guessNpmName(String path) {
        String marker = "node_modules/";
        int index = path.lastIndexOf(marker);
        if (index < 0) return "";
        String tail = path.substring(index + marker.length());
        String[] parts = tail.split("/");
        if (parts.length == 0) return "";
        return parts[0].startsWith("@") && parts.length > 1 ? parts[0] + "/" + parts[1] : parts[0];
    }

    private String parentNodeModulesPath(String path) {
        int marker = path.lastIndexOf("/node_modules/");
        return marker < 0 ? null : path.substring(0, marker);
    }

    private String lockPackageKey(String path, JsonNode node) {
        if (path == null || node == null || !node.isObject()) return null;
        String name = node.path("name").asText(guessNpmName(path));
        String version = node.path("version").asText();
        return name.isBlank() || version.isBlank() ? null : "npm|" + name.toLowerCase(Locale.ROOT) + "|" + version;
    }

    private ExtractionResult parseCycloneDx(String content) {
        JsonNode root = readJson(content);
        if (!root.path("bomFormat").asText().equalsIgnoreCase("CycloneDX")) {
            throw new InvalidManifestException("The SBOM is not a CycloneDX JSON document.");
        }
        String rootRef = root.path("metadata").path("component").path("bom-ref").asText();
        Set<String> directRefs = new HashSet<>();
        for (JsonNode relationship : root.path("dependencies")) {
            if (relationship.path("ref").asText().equals(rootRef)) {
                relationship.path("dependsOn").forEach(ref -> directRefs.add(ref.asText()));
            }
        }
        List<ExtractedDependency> dependencies = new ArrayList<>();
        List<String> warnings = new ArrayList<>();
        for (JsonNode component : root.path("components")) {
            if (component.path("type").asText().equals("application")) continue;
            String purl = component.path("purl").asText();
            String version = component.path("version").asText();
            String[] parsed = parsePurl(purl);
            if (parsed == null || version.isBlank()) {
                warnings.add("Skipped component without a supported versioned purl: " + component.path("name").asText("unnamed component") + ".");
                continue;
            }
            dependencies.add(new ExtractedDependency(parsed[0], parsed[1], version,
                    directRefs.contains(component.path("bom-ref").asText()),
                    component.path("scope").asText().equals("optional") ? "development" : "production", purl, null));
        }
        if (directRefs.isEmpty()) warnings.add("The SBOM has no root dependency relationships; component direct/transitive status is unknown.");
        return result(dependencies, warnings);
    }

    private String[] parsePurl(String purl) {
        if (purl == null || !purl.startsWith("pkg:")) return null;
        int slash = purl.indexOf('/');
        if (slash < 0) return null;
        String ecosystem = purl.substring(4, slash).toLowerCase(Locale.ROOT);
        if (!ecosystem.equals("npm") && !ecosystem.equals("maven")) return null;
        String raw = purl.substring(slash + 1);
        int query = raw.indexOf('?');
        if (query >= 0) raw = raw.substring(0, query);
        int version = raw.lastIndexOf('@');
        if (version > 0) raw = raw.substring(0, version);
        String name = URLDecoder.decode(raw, StandardCharsets.UTF_8);
        if (ecosystem.equals("maven")) {
            int groupSlash = name.lastIndexOf('/');
            if (groupSlash > 0) name = name.substring(0, groupSlash).replace('/', '.') + ":" + name.substring(groupSlash + 1);
            ecosystem = "Maven";
        }
        return new String[]{ecosystem, name};
    }

    private ExtractionResult parsePom(String content) {
        try {
            DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();
            factory.setNamespaceAware(true);
            factory.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
            factory.setFeature("http://xml.org/sax/features/external-general-entities", false);
            factory.setFeature("http://xml.org/sax/features/external-parameter-entities", false);
            factory.setAttribute(XMLConstants.ACCESS_EXTERNAL_DTD, "");
            factory.setAttribute(XMLConstants.ACCESS_EXTERNAL_SCHEMA, "");
            Document document = factory.newDocumentBuilder().parse(new InputSource(new StringReader(content)));
            Element project = document.getDocumentElement();
            Element propertiesNode = child(project, "properties");
            Map<String, String> properties = new HashMap<>();
            if (propertiesNode != null) {
                NodeList nodes = propertiesNode.getChildNodes();
                for (int i = 0; i < nodes.getLength(); i++) {
                    Node node = nodes.item(i);
                    if (node instanceof Element element) properties.put(localName(element), element.getTextContent().trim());
                }
            }
            Element parent = child(project, "parent");
            String group = text(project, "groupId");
            if (group.isBlank() && parent != null) group = text(parent, "groupId");
            String projectVersion = text(project, "version");
            if (projectVersion.isBlank() && parent != null) projectVersion = text(parent, "version");
            properties.putIfAbsent("project.groupId", group);
            properties.putIfAbsent("pom.groupId", group);
            properties.putIfAbsent("project.version", projectVersion);
            properties.putIfAbsent("pom.version", projectVersion);

            List<ExtractedDependency> dependencies = new ArrayList<>();
            List<String> warnings = new ArrayList<>();
            Element dependencyList = child(project, "dependencies");
            int declaredDependencies = 0;
            if (dependencyList != null) {
                for (Element dependency : children(dependencyList, "dependency")) {
                    declaredDependencies++;
                    String depGroup = resolve(text(dependency, "groupId"), properties);
                    String artifact = resolve(text(dependency, "artifactId"), properties);
                    String version = resolve(text(dependency, "version"), properties);
                    String scope = resolve(text(dependency, "scope"), properties);
                    if (scope.isBlank()) scope = "compile";
                    boolean optional = text(dependency, "optional").equalsIgnoreCase("true");
                    if (depGroup.isBlank() || artifact.isBlank() || version.isBlank()) {
                        warnings.add("Skipped a Maven dependency with a missing or unresolved group, artifact, or version.");
                        continue;
                    }
                    String name = depGroup + ":" + artifact;
                    String classifiedScope = optional || Set.of("test", "provided", "system").contains(scope)
                            ? "development" : "production";
                    dependencies.add(new ExtractedDependency("Maven", name, version, true, classifiedScope,
                            "pkg:maven/" + depGroup + "/" + artifact + "@" + version, null));
                }
            }
            if (dependencies.isEmpty() && declaredDependencies > 0) {
                throw new InvalidManifestException("This pom.xml declares dependencies, but their versions are inherited from a parent or dependency-management BOM. The scanner needs resolved versions; generate and upload a CycloneDX JSON SBOM (for example, run the CycloneDX Maven plugin)." );
            }
            warnings.add("Maven POM extraction lists declared dependencies; transitive resolution requires a resolved SBOM.");
            return result(dependencies, warnings);
        } catch (InvalidManifestException exception) {
            throw exception;
        } catch (Exception exception) {
            throw new InvalidManifestException("Invalid or unsafe Maven POM XML.", exception);
        }
    }

    private Element child(Element parent, String name) {
        for (Node node = parent.getFirstChild(); node != null; node = node.getNextSibling()) {
            if (node instanceof Element element && localName(element).equals(name)) return element;
        }
        return null;
    }

    private List<Element> children(Element parent, String name) {
        List<Element> result = new ArrayList<>();
        for (Node node = parent.getFirstChild(); node != null; node = node.getNextSibling()) {
            if (node instanceof Element element && localName(element).equals(name)) result.add(element);
        }
        return result;
    }

    private String text(Element parent, String name) {
        Element element = child(parent, name);
        return element == null ? "" : element.getTextContent().trim();
    }

    private String localName(Element element) {
        return element.getLocalName() == null ? element.getTagName() : element.getLocalName();
    }

    private String resolve(String raw, Map<String, String> properties) {
        String result = raw == null ? "" : raw.trim();
        for (int iteration = 0; iteration < 10; iteration++) {
            Matcher matcher = PROPERTY.matcher(result);
            StringBuffer replaced = new StringBuffer();
            boolean found = false;
            while (matcher.find()) {
                String value = properties.get(matcher.group(1));
                if (value == null) value = matcher.group();
                else found = true;
                matcher.appendReplacement(replaced, Matcher.quoteReplacement(value));
            }
            matcher.appendTail(replaced);
            result = replaced.toString();
            if (!found) break;
        }
        return PROPERTY.matcher(result).find() ? "" : result;
    }

    private JsonNode readJson(String content) {
        try {
            JsonNode root = objectMapper.readTree(content);
            if (root == null || !root.isObject()) throw new InvalidManifestException("The JSON document must contain an object at its root.");
            return root;
        } catch (InvalidManifestException exception) {
            throw exception;
        } catch (Exception exception) {
            throw new InvalidManifestException("Invalid JSON document.", exception);
        }
    }

    private ExtractionResult result(List<ExtractedDependency> dependencies, List<String> warnings) {
        Map<String, ExtractedDependency> unique = new LinkedHashMap<>();
        for (ExtractedDependency dependency : dependencies) {
            String key = dependency.ecosystem().toLowerCase(Locale.ROOT) + "|" + dependency.packageName().toLowerCase(Locale.ROOT) + "|" + dependency.version();
            ExtractedDependency previous = unique.get(key);
            if (previous == null || (!previous.direct() && dependency.direct())) unique.put(key, dependency);
        }
        List<ExtractedDependency> sorted = unique.values().stream()
                .sorted(Comparator.comparing(ExtractedDependency::ecosystem).thenComparing(ExtractedDependency::packageName, String.CASE_INSENSITIVE_ORDER)
                        .thenComparing(ExtractedDependency::version)).toList();
        return new ExtractionResult(sorted, warnings);
    }
}

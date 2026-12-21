package tn.vulnexus.graphe_dependances;

import java.util.List;

public record GraphResponse(String projectName, String rootId, List<NodeResult> nodes,
                            List<GraphEdge> edges, List<String> warnings) {
    public record NodeResult(String id, String name, String version, String ecosystem,
                             String type, String relation, Integer depth) {}
}

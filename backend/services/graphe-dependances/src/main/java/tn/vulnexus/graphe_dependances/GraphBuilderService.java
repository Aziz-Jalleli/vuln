package tn.vulnexus.graphe_dependances;

import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import static org.springframework.http.HttpStatus.BAD_REQUEST;

@Service
public class GraphBuilderService {
    public GraphResponse build(GraphRequest request) {
        Map<String, GraphNode> nodesById = new LinkedHashMap<>();
        for (GraphNode node : request.nodes()) {
            if (nodesById.putIfAbsent(node.id(), node) != null) {
                throw new ResponseStatusException(BAD_REQUEST, "Duplicate graph node id: " + node.id());
            }
        }
        GraphNode root = nodesById.get(request.rootId());
        if (root == null || !root.type().equals("project")) {
            throw new ResponseStatusException(BAD_REQUEST, "rootId must identify a node with type 'project'.");
        }

        Map<String, List<String>> adjacency = new HashMap<>();
        Set<String> uniqueEdges = new HashSet<>();
        List<GraphEdge> edges = new ArrayList<>();
        for (GraphEdge edge : request.edges()) {
            if (!nodesById.containsKey(edge.from()) || !nodesById.containsKey(edge.to())) {
                throw new ResponseStatusException(BAD_REQUEST, "Every edge must reference existing node ids.");
            }
            if (edge.from().equals(edge.to())) {
                throw new ResponseStatusException(BAD_REQUEST, "A node cannot depend on itself.");
            }
            String key = edge.from() + "\u0000" + edge.to();
            if (uniqueEdges.add(key)) {
                edges.add(edge);
                adjacency.computeIfAbsent(edge.from(), ignored -> new ArrayList<>()).add(edge.to());
            }
        }

        Map<String, Integer> depths = new HashMap<>();
        ArrayDeque<String> queue = new ArrayDeque<>();
        depths.put(request.rootId(), 0);
        queue.add(request.rootId());
        while (!queue.isEmpty()) {
            String current = queue.removeFirst();
            int nextDepth = depths.get(current) + 1;
            for (String child : adjacency.getOrDefault(current, List.of())) {
                if (depths.putIfAbsent(child, nextDepth) == null) queue.addLast(child);
            }
        }

        List<GraphResponse.NodeResult> results = new ArrayList<>();
        List<String> warnings = new ArrayList<>();
        int unreachable = 0;
        for (GraphNode node : nodesById.values()) {
            Integer depth = depths.get(node.id());
            String relation = node.id().equals(request.rootId()) ? "root"
                    : depth == null ? "unreachable" : depth == 1 ? "direct" : "transitive";
            if (depth == null) unreachable++;
            results.add(new GraphResponse.NodeResult(node.id(), node.name(), node.version(), node.ecosystem(),
                    node.type(), relation, depth));
        }
        if (unreachable > 0) warnings.add(unreachable + " nœud(s) ne sont pas accessibles depuis la racine du projet.");
        return new GraphResponse(request.projectName(), request.rootId(), results, edges, warnings);
    }
}

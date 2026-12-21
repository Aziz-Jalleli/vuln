package tn.vulnexus.graphe_dependances;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

public record GraphRequest(
        @NotBlank @Size(max = 200) String projectName,
        @NotBlank @Size(max = 500) String rootId,
        @NotEmpty @Size(max = 10_000) List<@Valid @NotNull GraphNode> nodes,
        @Size(max = 50_000) List<@Valid @NotNull GraphEdge> edges
) {
    public GraphRequest {
        edges = edges == null ? List.of() : Collections.unmodifiableList(new ArrayList<>(edges));
    }
}

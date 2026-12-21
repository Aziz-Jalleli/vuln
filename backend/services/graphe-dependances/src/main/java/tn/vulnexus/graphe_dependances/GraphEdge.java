package tn.vulnexus.graphe_dependances;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record GraphEdge(
        @NotBlank @Size(max = 500) String from,
        @NotBlank @Size(max = 500) String to
) {}

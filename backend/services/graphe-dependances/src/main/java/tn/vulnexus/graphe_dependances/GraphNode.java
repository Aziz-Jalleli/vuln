package tn.vulnexus.graphe_dependances;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

public record GraphNode(
        @NotBlank @Size(max = 500) String id,
        @NotBlank @Size(max = 500) String name,
        @Size(max = 200) String version,
        @Size(max = 20) String ecosystem,
        @NotBlank @Pattern(regexp = "project|dependency") String type
) {}

package tn.vulnexus.graphe_dependances;

import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/v1/graphs")
public class GraphController {
    private final GraphBuilderService graphBuilderService;

    public GraphController(GraphBuilderService graphBuilderService) {
        this.graphBuilderService = graphBuilderService;
    }

    @PostMapping
    public GraphResponse build(@Valid @RequestBody GraphRequest request) {
        return graphBuilderService.build(request);
    }

    @GetMapping("/health")
    public Map<String, String> health() {
        return Map.of("status", "UP");
    }
}

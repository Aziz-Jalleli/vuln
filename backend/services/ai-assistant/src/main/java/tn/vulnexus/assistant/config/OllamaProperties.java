package tn.vulnexus.assistant.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "vulnexus.ollama")
public record OllamaProperties(String baseUrl, String chatModel, String embeddingModel) { }

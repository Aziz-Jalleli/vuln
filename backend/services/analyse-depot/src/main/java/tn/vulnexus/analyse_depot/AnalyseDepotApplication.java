package tn.vulnexus.analyse_depot;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableAsync;

@SpringBootApplication
@EnableAsync
public class AnalyseDepotApplication {
    public static void main(String[] args) {
        SpringApplication.run(AnalyseDepotApplication.class, args);
    }
}

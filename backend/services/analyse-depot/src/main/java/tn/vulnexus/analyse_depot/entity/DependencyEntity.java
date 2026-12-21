package tn.vulnexus.analyse_depot.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;

@Entity
@Table(name = "scan_dependencies")
public class DependencyEntity {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "scan_id", nullable = false)
    private ScanEntity scan;

    @Column(nullable = false, length = 20)
    private String ecosystem;

    @Column(name = "package_name", nullable = false, length = 500)
    private String packageName;

    @Column(nullable = false, length = 200)
    private String version;

    @Column(nullable = false)
    private boolean direct;

    @Column(nullable = false, length = 20)
    private String scope;

    @Column(length = 1500)
    private String purl;

    @Column(name = "parent_key", length = 1000)
    private String parentKey;

    @Column(name = "maintenance_risk", length = 20)
    private String maintenanceRisk;

    @Column(name = "maintenance_risk_scores_json", columnDefinition = "text")
    private String maintenanceRiskScoresJson;

    @Column(name = "package_context_json", columnDefinition = "text")
    private String packageContextJson;

    public DependencyEntity() {}

    public Long getId() { return id; }
    public ScanEntity getScan() { return scan; }
    public void setScan(ScanEntity scan) { this.scan = scan; }
    public String getEcosystem() { return ecosystem; }
    public void setEcosystem(String ecosystem) { this.ecosystem = ecosystem; }
    public String getPackageName() { return packageName; }
    public void setPackageName(String packageName) { this.packageName = packageName; }
    public String getVersion() { return version; }
    public void setVersion(String version) { this.version = version; }
    public boolean isDirect() { return direct; }
    public void setDirect(boolean direct) { this.direct = direct; }
    public String getScope() { return scope; }
    public void setScope(String scope) { this.scope = scope; }
    public String getPurl() { return purl; }
    public void setPurl(String purl) { this.purl = purl; }
    public String getParentKey() { return parentKey; }
    public void setParentKey(String parentKey) { this.parentKey = parentKey; }
    public String getMaintenanceRisk() { return maintenanceRisk; }
    public void setMaintenanceRisk(String maintenanceRisk) { this.maintenanceRisk = maintenanceRisk; }
    public String getMaintenanceRiskScoresJson() { return maintenanceRiskScoresJson; }
    public void setMaintenanceRiskScoresJson(String maintenanceRiskScoresJson) { this.maintenanceRiskScoresJson = maintenanceRiskScoresJson; }
    public String getPackageContextJson() { return packageContextJson; }
    public void setPackageContextJson(String packageContextJson) { this.packageContextJson = packageContextJson; }
}

-- Synthetic demonstration rows only; safe to re-run on the same database.
INSERT INTO scans (id, project_name, filename, status, scope_name, created_at, completed_at, warnings_json)
VALUES ('00000000-0000-4000-8000-000000000301', 'demo-seed', 'package-lock.json', 'COMPLETED', 'production',
        TIMESTAMPTZ '2026-01-01 12:00:00+00', TIMESTAMPTZ '2026-01-01 12:00:02+00', '[]')
ON CONFLICT (id) DO NOTHING;

INSERT INTO scan_dependencies (id, scan_id, ecosystem, package_name, version, direct, scope, purl, maintenance_risk,
                               maintenance_risk_scores_json, package_context_json)
VALUES (900001, '00000000-0000-4000-8000-000000000301', 'npm', 'demo-vulnerable-package', '1.0.0', TRUE,
        'production', 'pkg:npm/demo-vulnerable-package@1.0.0', 'medium',
        '{"low":0.2,"medium":0.6,"high":0.2}', NULL)
ON CONFLICT (id) DO NOTHING;

INSERT INTO scan_vulnerabilities (id, scan_id, dependency_id, vulnerability_id, risk_score, priority,
                                  vulnerability_json, risk_json, warning)
VALUES (900001, '00000000-0000-4000-8000-000000000301', 900001, 'DEMO-CVE-0001', 72, 'HIGH',
        '{"id":"DEMO-CVE-0001","summary":"Synthetic seed finding for UI and report demonstrations."}',
        '{"score":72,"priority":"HIGH"}', 'Synthetic seed row; not a real advisory.')
ON CONFLICT (id) DO NOTHING;

SELECT setval(pg_get_serial_sequence('scan_dependencies', 'id'), GREATEST((SELECT COALESCE(MAX(id), 1) FROM scan_dependencies), 1), TRUE);
SELECT setval(pg_get_serial_sequence('scan_vulnerabilities', 'id'), GREATEST((SELECT COALESCE(MAX(id), 1) FROM scan_vulnerabilities), 1), TRUE);

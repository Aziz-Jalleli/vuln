# Scanner test manifests

Upload these files separately to test dependency extraction and vulnerability lookup:

- Maven: `maven/pom.xml`
- npm: `npm/package.json`

The versions are intentionally old for scanner demonstrations. Do not use these manifests in an application or deploy them. The `package.json` test contains direct dependencies only; use a resolved `package-lock.json` or CycloneDX SBOM to test transitive npm dependencies.

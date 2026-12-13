# Security policy

## Reporting

Please report vulnerabilities privately through GitHub's
[private vulnerability reporting](https://github.com/mqfarooqi1/gitscenario/security/advisories/new)
for this repository. Do not open a public issue. Include the version, a minimal reproduction
(a repository or file that triggers it) and the impact you observed.

## Scope

In scope: anything that lets a scanned repository execute code, read or write outside its
checkout, leak credentials or local paths, exhaust resources beyond the configured budgets,
or inject script into the HTML viewer. See [docs/security/THREAT_MODEL.md](docs/security/THREAT_MODEL.md)
for the threats already considered and their mitigations.

## Supported versions

Only the latest release receives fixes while the project is pre-1.0.

# Security qualification

1 December 2026 · Implementation on `main` · [`4e42d55fbdc22edc220e0e4be2c030b1d961d0b1`](https://github.com/Ovic-Labs/EON/commit/4e42d55fbdc22edc220e0e4be2c030b1d961d0b1)

GitHub showed zero open code-scanning alerts on main (two closed), zero open Dependabot alerts and zero open secret-scanning alerts. The dependency audit found no known vulnerabilities in its installed environment. CodeQL succeeded. The simulator enforces packet bounds and the default server enforces configured authentication without requiring the ML runtime. Container image CVE coverage, deployment-specific access control, TLS, backup retention and key rotation remain open. [CodeQL 46571620586](https://github.com/Ovic-Labs/EON/actions/runs/46571620586).

## Historical evidence through 29 November

28 November 2026 · Unified SDK 0.2.1 · Locally tested implementation `8dd4e94535641309509d48bfd89ccbc540e60aff` · Upstream base `97496b753f877c212f7f05d6a72092e1b98231d1`.

Review covered bootstrap configuration, ML evaluation input validation and the existing privacy and security test suites. `live/server.py` now rejects invalid startup roles without echoing the supplied credential. `docker-compose.yml` forwards operator-supplied credentials; the repository contains no new secret value. The on-device SDK continues to operate without credentials.

The focused test exercises malformed role handling. A separate privacy/security/SDK run passed 20 checks and encountered one missing optional ML runtime dependency. Upstream scanning succeeded at 97496b7. No assertion of zero current alerts, a final revision dependency audit, a complete secret-history scan, or external penetration testing is made here.

Before deployment, review the exact image and dependency graph, rotate staging credentials, verify revocation and session isolation through TLS, and exercise backup deletion and recovery under the host's retention policy. Status: IN PROGRESS.

In the latest full runs the tensor-contract and privacy/security tests passed on both interpreters. Local TLS with a transient certificate verified /health and /ready returning 200, /api/devices returning 401 without a credential and 200 with an operator credential. pip-audit checked 31 pinned runtime and media dependencies from the 3.12 test environment with zero reported advisories or skipped packages. detect-secrets scanned tracked Python, YAML, TOML, JS, Markdown, JSON and HTML files. Review of all eight hits found seven checksum constants or fixtures and one test-only consent string. GitHub security dashboard APIs returned 401 on the available REST path. Authenticated GitHub write was refused. Private alerts, image advisories, historical secret scanning, persistent revocation across processes and target host encryption remain unverified. In-process registry revocation and deployment-controlled inference approval pins are distinct controls. The later deployment-lease change adds expiry checks at inference time. See the deployment guide for lease withdrawal, timing assumptions and host responsibilities.

# Release evidence and required approvals

1 December 2026 · Implementation on `main` · [`4e42d55fbdc22edc220e0e4be2c030b1d961d0b1`](https://github.com/Ovic-Labs/EON/commit/4e42d55fbdc22edc220e0e4be2c030b1d961d0b1)

Python 3.11 and 3.12 each passed 248 tests with one module skipped and one warning. The matrix omits Playwright from its Python environment. The dedicated Chromium job passed all three browser tests with simulated media. Lint, formatting, ERS mypy, pip-audit, CPU container checks and clean wheel and source installation jobs passed. [ERS CI 46571621089](https://github.com/Ovic-Labs/EON/actions/runs/46571621089).

GitHub showed zero open code-scanning alerts on main (two closed), zero open Dependabot alerts and zero open secret-scanning alerts. The dependency audit found no known vulnerabilities in its installed environment. CodeQL succeeded. The simulator enforces packet bounds and the default server enforces configured authentication without requiring the ML runtime. Container image CVE coverage, deployment-specific access control, TLS, backup retention and key rotation remain open. [CodeQL 46571620586](https://github.com/Ovic-Labs/EON/actions/runs/46571620586).

**Hold v0.2.2.** SDK metadata remains 0.2.1. Staging operations, OEM hardware and independently evaluated commercial models require owner evidence. No package or release was published.

## Historical evidence through 29 November

28 November 2026 · Unified SDK 0.2.1 · Locally tested implementation `8dd4e94535641309509d48bfd89ccbc540e60aff` · Upstream base `97496b753f877c212f7f05d6a72092e1b98231d1`.

| Check | Evidence required before promotion | State |
| --- | --- | --- |
| Source | Verified direct commit on authorized branch and branch-tip CI | Local revisions only |
| Engineering | All critical tests pass on 3.11 and 3.12, including ONNX and browser checks | 239 passed per interpreter in local 3.11/3.12 runs, remote Actions pending |
| Packaging | Eight distributions, independent clean installs, recorded toolchain and artifact hashes | Local builds available; registry approval pending |
| Scientific | Approved dataset and model rights, subject-independent splits, calibrated facial and speech holdouts, fusion evidence, per-class results, macro-F1 ≥0.40 | Blocked |
| Privacy | Host consent, identity, retention, export, deletion and restore acceptance | SDK tests available; deployment review pending |
| Security | Final SHA CodeQL, dependency and secret scans, reviewed open alerts and TLS/RBAC check | Pending |
| Reliability | Host-specific latency, throughput, soak and recovery targets | Concurrent SDK, synthetic media and loopback API measured. Target soak pending |
| Hardware | Approved physical robot bench, independently verified interlocks and recorded acceptance | Blocked |
| Release | Owner approval for artifact signing, stable release and public registry | Pending |

Do not advance a stable tag or commercial model approval until the corresponding evidence is recorded. Recompute hashes after any artifact change. No deployment, tag, external registry upload or physical action was performed.

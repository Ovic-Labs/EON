# Release evidence and required approvals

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

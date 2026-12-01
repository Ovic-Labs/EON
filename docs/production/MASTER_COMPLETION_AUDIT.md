# EON qualification audit

1 December 2026 · Implementation on `main` · [`4e42d55fbdc22edc220e0e4be2c030b1d961d0b1`](https://github.com/Ovic-Labs/EON/commit/4e42d55fbdc22edc220e0e4be2c030b1d961d0b1)

## Current decision

**PUBLISHED ENGINEERING QUALIFICATION. Commercial emotion recognition and production rollout remain blocked.**

The baseline was `f892becef2b0f44fa548ec53e7336113bcaf90ef`. Merge #15 already incorporated the prior qualification branch. At inspection, GitHub listed zero open issues and pull requests. The November audit below records historical evidence.

| Confirmed baseline defect | Repaired implementation | Verification |
|---|---|---|
| The checksum and CPU session could refer to different bytes | `models/loader.py` in ERS | Digest mismatch rejected before parsing, CPU tensor contracts passed |
| Holdout inference reopened weights and reread the hash | `training/pipeline.py` in ERS | Evaluation uses the contract-verified session and digest |
| Default web startup depended on optional weights in the working directory | `live/server.py` in ERS | Startup, readiness and anonymous-access regression |
| Invalid packets could refresh the simulated sensor link | `src/ovic_eon/hardware.py` | Payload and watchdog regression tests |
| The CI container check only constructed an app object | `.github/workflows/ers-ci.yml` | Real container lifecycle and HTTP probes |

Python 3.11 and 3.12 each passed 248 tests with one module skipped and one warning. The matrix omits Playwright from its Python environment. The dedicated Chromium job passed all three browser tests with simulated media. Lint, formatting, ERS mypy, pip-audit, CPU container checks and clean wheel and source installation jobs passed. [ERS CI 46571621089](https://github.com/Ovic-Labs/EON/actions/runs/46571621089).

The clean installed wheel returned ERS `model_unvalidated`, EMS `available`, HBU `explain`, ERE `explain`, PSE `professional`, SIE `completed` and ERG “I hear that this is difficult. Open the setup screen.” The request included an explicit self-report and host-approved text. EMS encrypted backup restoration, deletion and scoped retrieval, ERE strategy selection, PSE profiles, SIE interruption/timeouts, ERG bounded output and HBU request grammar are covered by the engine suite.

GitHub showed zero open code-scanning alerts on main (two closed), zero open Dependabot alerts and zero open secret-scanning alerts. The dependency audit found no known vulnerabilities in its installed environment. CodeQL succeeded. The simulator enforces packet bounds and the default server enforces configured authentication without requiring the ML runtime. Container image CVE coverage, deployment-specific access control, TLS, backup retention and key rotation remain open. [CodeQL 46571620586](https://github.com/Ovic-Labs/EON/actions/runs/46571620586).

The real Chromium job passed the full simulated-media lifecycle and device telemetry, permission denial and WebSocket recovery, and API authentication and responsive desktop/mobile tests. Default service startup in a checkout previously failed when ONNX Runtime was absent. The factory now starts with the default ERS configuration. An explicit deployment can still supply weights. A real local HTTP probe confirmed liveness, service readiness, unqualified inference and denial of anonymous model access. Physical devices, keyboard-only and screen-reader acceptance on the OEM installation remain open.

The installed wheel completed 100 sequential and 1,000 eight-worker scripted turns without errors. Sequential p50/p95/p99 were 2.63/4.21/4.84 ms at 345.16 turns/s. Concurrent values were 43.97/65.00/125.30 ms at 175.18 turns/s. Process CPU times were 0.28 and 8.91 seconds. Process peak RSS reached 118452 and 122420 KiB. Each request created a temporary SQLite store. Measurements used inclusive percentiles and exclude media inference, network, speech and actuation.

The runner launched the image with its default command, restricted networking to container loopback, verified the non-root runtime, waited for /health, checked /ready, required HTTP 401 at /api/models and stopped the container. The host still needs staging TLS, operator credentials, observability, encrypted persistence and a restore and rollback rehearsal.

Remaining external gates require a rights-cleared corpus with participant-independent holdout data, OEM hardware and independent interlock tests, staging credentials and infrastructure, target workload SLOs and a production security review. A stable release remains withheld.

## Historical evidence through 29 November

28 November 2026 · Unified SDK 0.2.1 · Locally tested implementation `8dd4e94535641309509d48bfd89ccbc540e60aff` · Upstream base `97496b753f877c212f7f05d6a72092e1b98231d1`.

The default branch was main. GitHub listed ten branches, no open issues or pull requests, and Git advertised no tags. ERS CI run 46131345091 and the scanning workflow 46131345482 succeeded on the upstream base. These runs predate the remediation. Qualification includes the seven packages, the unified wheel, the ERS API and browser console, training and evaluation, Compose deployment and OEM integration.

| Phase | Status | Evidence and outstanding acceptance |
| --- | --- | --- |
| 1 ERS | BLOCKED for scientific acceptance | Facial and speech baseline hashes match their records. Both records prohibit commercial use. A rights-cleared, independent evaluation of both modalities and their fusion is outstanding. |
| 2 EMS | IMPLEMENTED | Scoped SQLite retrieval, deletion, TTL, backup recovery and confirmed preferences have unit coverage. Host authorization and production retention configuration require deployment acceptance. |
| 3 ERE | IMPLEMENTED | Deterministic strategy selection tested with optional memory and qualified observations. |
| 4 PSE | IMPLEMENTED | Profile selection and pause delivery are covered by the focused suite. |
| 5 SIE | IMPLEMENTED | Session isolation, timeout, pause and stale turn tests. Host playback cancellation requires bench verification. |
| 6 ERG | IMPLEMENTED | Bounded approved text and suppressed output tested. |
| 7 HBU | IMPLEMENTED | English request grammar, ambiguity and explicit self-reports tested. Longitudinal behaviour-pattern analysis remains outside this implementation. |
| 8 Integration | COMPLETE for the scripted turn | A fresh installation ran the SDK check. Concurrent physical-device operation is open. |
| 9 SDK/API | IMPLEMENTED | Wheel and in-process execution tested. Malformed bootstrap roles now fail closed. End-to-end API deployment remains open. |
| 10 Frontend | IMPLEMENTED | Text examples are live SDK calls. Browser qualification exists on the upstream base. Physical camera, permission and accessibility acceptance on the release build remain open. |
| 11 Security/privacy | IN PROGRESS | Auth configuration corrected. Recheck dependency advisories, protected alert inventory and host controls against final SHA. |
| 12 Tests | IN PROGRESS | 239 tests passed locally on each supported Python version, including ONNX and simulated media. Remote Actions outstanding. |
| 13 Performance | IN PROGRESS | 100 sequential and 1,000 concurrent fixture turns measured. Synthetic media and loopback API timings are in the test report. Target hardware load, soak and fault acceptance open. |
| 14 Hardware | BLOCKED for physical qualification | Simulated sensor port, watchdog and stop/reset transitions tested. OEM controller, hardware interlock and acceptance sign-off required. |
| 15 CI/CD | IMPLEMENTED | Upstream checks exist. Proposed revision awaits publication and CI. |
| 16 Packaging | IMPLEMENTED | Eight wheels and eight sdists built. Separate clean installs exercised. Registry publication requires release authorization. |
| 17 Documentation | IN PROGRESS | Qualification, deployment and evidence reports added. Historical phase reports describe their original commits. |
| 18 Deployment | BLOCKED for acceptance | Compose and TLS configuration exist. Need container runtime, staging certificates, authenticated smoke test and restore rehearsal. |
| 19 Qualification | BLOCKED | Scientific, operational, security and hardware evidence incomplete. |
| 20 Change management | IN PROGRESS | Local implementation commits are available. GitHub write permission and final CI required. |

Source inspection used `git ls-remote --tags origin`, GitHub branch, issue, PR and workflow queries, the package manifests and the existing qualification reports. See [test evidence](../quality/COMPLETE_TEST_QUALIFICATION_REPORT.md) for commands and environments. This audit inventories open engineering items and carries no commercial model approval.

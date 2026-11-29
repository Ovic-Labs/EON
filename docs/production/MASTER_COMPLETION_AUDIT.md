# EON qualification audit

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

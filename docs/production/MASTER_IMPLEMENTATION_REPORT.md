# Engineering remediation

1 December 2026 · Implementation on `main` · [`4e42d55fbdc22edc220e0e4be2c030b1d961d0b1`](https://github.com/Ovic-Labs/EON/commit/4e42d55fbdc22edc220e0e4be2c030b1d961d0b1)

The clean installed wheel returned ERS `model_unvalidated`, EMS `available`, HBU `explain`, ERE `explain`, PSE `professional`, SIE `completed` and ERG “I hear that this is difficult. Open the setup screen.” The request included an explicit self-report and host-approved text. EMS encrypted backup restoration, deletion and scoped retrieval, ERE strategy selection, PSE profiles, SIE interruption/timeouts, ERG bounded output and HBU request grammar are covered by the engine suite.

The real Chromium job passed the full simulated-media lifecycle and device telemetry, permission denial and WebSocket recovery, and API authentication and responsive desktop/mobile tests. Default service startup in a checkout previously failed when ONNX Runtime was absent. The factory now starts with the default ERS configuration. An explicit deployment can still supply weights. A real local HTTP probe confirmed liveness, service readiness, unqualified inference and denial of anonymous model access. Physical devices, keyboard-only and screen-reader acceptance on the OEM installation remain open.

Python 3.11 and 3.12 each passed 248 tests with one module skipped and one warning. The matrix omits Playwright from its Python environment. The dedicated Chromium job passed all three browser tests with simulated media. Lint, formatting, ERS mypy, pip-audit, CPU container checks and clean wheel and source installation jobs passed. [ERS CI 46571621089](https://github.com/Ovic-Labs/EON/actions/runs/46571621089).

## Historical evidence through 29 November

28 November 2026 · Unified SDK 0.2.1 · Locally tested implementation `8dd4e94535641309509d48bfd89ccbc540e60aff` · Upstream base `97496b753f877c212f7f05d6a72092e1b98231d1`.

| Commit | Changed components | Root cause and correction |
| --- | --- | --- |
| 2aac1c2 | ERS evaluation/dataset.py, training/pipeline.py | Digest verification admitted empty or malformed inventories and skipped a configured manifest when its path was missing. JSON and CSV now require unique sample IDs and nonempty string subjects and labels. When supplied to training, the independently hashed inventory must match all ingested sample identities and labels. |
| 2aac1c2 | live/server.py, docker-compose.yml | Unknown role names defaulted to operator and incomplete entries were ignored. Startup rejects both. Compose passes the operator-provided bootstrap setting into the authenticated service. |
| 2aac1c2 | ovic_eon/hardware.py, test_qualification_inputs.py | Added a process-local sensor simulator with a timed link, reset and latched stop. Added regression tests for inventory, roles and fault transitions. |
| 2aac1c2 | ERS provenance register | Corrected the CREMA-D license description and removed an empty-file digest from the AffectNet inventory. |
| 8d9ba91 | evaluation/metrics.py, qualify_heldout_ers.py | Withheld predictions disappeared from per-class support and false negatives. Ground-truth counts now determine support and recall. The holdout loader normalizes subject identifiers and rejects training/validation overlap. |
| 0157dfa | evaluation/dataset.py, test_qualification_inputs.py | A recording reused under different subjects could cross partitions. Provided corpus-global session IDs and content digests are checked across all splits. Missing annotations still limit the guarantee. |

Run `git diff 97496b7..0157dfa --stat` to inspect the implementation and tests. See the quality report for the 82-test result and outstanding optional runtime check. Operators must still establish the provenance of actual media bytes and preserve trusted dataset digests separately from the inputs.

At 0325a20 the registry requires proof verification and a deployment-approved record. The facial, speech and text inference paths check the same record approval and artifact binding. Misspelled authentication settings now stop startup. The CI matrix builds and imports all seven standalone distributions away from the checkout.

8cc7ef4 binds inventoried session IDs and media hashes to ingested metadata, preserves model revocations during rediscovery and rechecks proof, weights and pin at activation. 8dd4e94 adds the eight-session integration test, direct loopback health and device probes, configurable test Chromium, isolated source-install CI and a configurable output path for the media benchmark. All six earlier commit objects remain intact on local main. An authenticated repository lookup reported account push access. An actual content write returned HTTP 403 and command-line Git lacked a credential.

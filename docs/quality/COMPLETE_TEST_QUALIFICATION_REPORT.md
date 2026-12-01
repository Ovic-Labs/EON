# Test and performance evidence

1 December 2026 · Implementation on `main` · [`4e42d55fbdc22edc220e0e4be2c030b1d961d0b1`](https://github.com/Ovic-Labs/EON/commit/4e42d55fbdc22edc220e0e4be2c030b1d961d0b1)

Python 3.11 and 3.12 each passed 248 tests with one module skipped and one warning. The matrix omits Playwright from its Python environment. The dedicated Chromium job passed all three browser tests with simulated media. Lint, formatting, ERS mypy, pip-audit, CPU container checks and clean wheel and source installation jobs passed. [ERS CI 46571621089](https://github.com/Ovic-Labs/EON/actions/runs/46571621089).

The installed wheel completed 100 sequential and 1,000 eight-worker scripted turns without errors. Sequential p50/p95/p99 were 2.63/4.21/4.84 ms at 345.16 turns/s. Concurrent values were 43.97/65.00/125.30 ms at 175.18 turns/s. Process CPU times were 0.28 and 8.91 seconds. Process peak RSS reached 118452 and 122420 KiB. Each request created a temporary SQLite store. Measurements used inclusive percentiles and exclude media inference, network, speech and actuation.

The real Chromium job passed the full simulated-media lifecycle and device telemetry, permission denial and WebSocket recovery, and API authentication and responsive desktop/mobile tests. Default service startup in a checkout previously failed when ONNX Runtime was absent. The factory now starts with the default ERS configuration. An explicit deployment can still supply weights. A real local HTTP probe confirmed liveness, service readiness, unqualified inference and denial of anonymous model access. Physical devices, keyboard-only and screen-reader acceptance on the OEM installation remain open.

Local Python 3.12.14 passed 99 focused tests, with external AnyIO and Starlette deprecations. A separate optional-runtime run returned 106 passes, 4 failures and 27 setup errors because ONNX Runtime was absent. The local browser run returned 14 passes and 3 failures because the system Chromium executable was missing. The remote browser and ML jobs exercised those paths. Local package builds produced eight wheels and eight sdists. The clean unified wheel passed pip check and eon-sdk-check outside the checkout.

Focused reproduction from the checkout in Bash:

```sh
python -m pytest -q packages/ers/tests/unit/test_{qualification_inputs,ems,ere,pse,sie,erg_hbu,robot_interaction,deployment_lease}.py packages/ers/tests/unit/test_onnx_contract_safety.py::test_model_loader_checks_supplied_artifact_before_parsing packages/ers/tests/privacy
```

One-minute continuous installed-SDK fixture run. Recorded turns, elapsed seconds, p50/p95/p99 milliseconds, process CPU seconds and peak RSS KiB respectively: `24413 60.00565556799995 [1.97, 4.34, 8.94] 58.96 123500`. Target-duration soak remains open.

## Historical evidence through 29 November

28 November 2026 · Unified SDK 0.2.1 · Locally tested implementation `8dd4e94535641309509d48bfd89ccbc540e60aff` · Upstream base `97496b753f877c212f7f05d6a72092e1b98231d1`.

Linux x86-64, Python 3.12.14. Commands below are relative to the repository unless indicated.

| Verification | Command or method | Observed result |
| --- | --- | --- |
| Focused SDK, evaluation and regression suite | `pytest -q packages/ers/tests/unit/test_qualification_inputs.py packages/ers/tests/unit/test_{ems,ere,pse,sie,erg_hbu,robot_interaction,evaluation_framework,evaluation_integrity_phase315}.py` (Bash) | 82 passed in 2.06 s. One AnyIO pytest deprecation warning. |
| Security/privacy and SDK checks | `pytest -q packages/ers/tests/{privacy,security} packages/ers/tests/live/test_unified_sdk.py` | 20 passed, 1 failed in 0.42 s. The tensor-contract test required ONNX Runtime, which was absent. AnyIO and Starlette test-client deprecation warnings. |
| Static checks | `ruff check .`, `ruff format --check .`, `mypy packages/ers/src` | Lint clean, formatting clean at check time, 104 ERS source files type-checked. Other engines lack this full mypy gate. |
| Distribution build | `python -m build --no-isolation` on root and each package with separate output directory | Eight wheels and eight sdists. Two builds in the same toolchain produced identical bytes at the first remediation revision. |
| Clean installs | Separate fresh venvs, `pip install /tmp/cert-dist/ovic*.whl` or `pip install /tmp/cert-dist/eon_*.whl` | Unified command executed outside checkout. Seven standalone imports verified in their own environment. |
| Runtime measurement | 100 sequential calls to `await ovic_eon.check.check()`, same Python process, fresh temporary EMS store per check | 100 completed. Wall time p50 1.63, p95 2.34, p99 3.49 ms. CPU 0.18 s total. Process peak RSS 103716 KiB. |

The benchmark includes SQLite construction and the synthetic transcript turn. It excludes process startup, camera, microphone, ONNX inference, network and robot playback. Percentiles use inclusive sample quantiles. Memory is process peak, not a leak measurement. No deployment SLO follows from this fixture.

Full-suite Python 3.11/3.12 verification, raw sensor latency, concurrent streaming, soak, startup measurements and target-specific thresholds remain open. Upstream CI at the base succeeded. GitHub has no workflow result for these local revisions.

Revision 0325a20 added the test_model_registry_governance_and_checkpoint_integrity node from test_phase_3_2_modalities_and_fusion.py to the focused command above. The expanded suite passed 84 tests in 1.96 seconds with one AnyIO warning. Ruff lint and formatting passed, and mypy passed on 104 source files. Rebuilt all eight distribution pairs, reinstalled the unified and standalone wheels into separate environments, ran pip check in both, imported the seven standalone modules and ran eon-sdk-check outside the checkout. The turn completed with ERS reporting model_unvalidated.

## Latest qualification run

Historical runs above describe earlier revisions. The exact tested source is identified at the top of this report.

| Check | Observed result |
|---|---|
| EON_TEST_CHROMIUM set to Chromium 158, python -m pytest -q -ra packages/ers/tests | 239 passed on Python 3.11.18 in 18.51 s, one external Starlette deprecation. 239 passed on Python 3.12.14 in 19.57 s, external Starlette and AnyIO deprecations. No skips. |
| ruff check ., ruff format --check ., mypy packages/ers/src | All pass, 239 Python files formatted and 104 ERS modules type-checked. |
| python -m build --no-isolation on root and seven packages | 8 wheels and 8 sdists. Four isolated Python 3.12 environments installed unified wheel, unified sdist, standalone wheels or standalone sdists. All imported seven engines and passed uv pip check away from the checkout. Both unified installs passed eon-sdk-check. |
| pytest packages/ers/tests/integration/test_seven_engines.py | Eight concurrent independent turns completed under a 30-second timeout. |
| Installed SDK script, 100 sequential turns | p50/p95/p99 2.94/3.78/6.33 ms. CPU 0.30 s, peak RSS 104024 KiB. |
| 1,000 scripted turns, 8 workers | p50/p95/p99 39.99/59.97/75.92 ms. 5.07 s elapsed, 7.70 s CPU, peak RSS 108376 KiB. Zero failed turns. |
| 200 loopback Uvicorn health requests | p50/p95/p99 0.85/3.36/5.86 ms. Every request returned healthy. |
| run_stage_benchmarks(100, 5, output_path), synthetic JPEG and PCM | In-process manager p50/p95/p99 18.832/36.399/52.867 ms. Facial inference 0.457/0.804/3.143 ms. Speech feature and inference stage 8.043/15.604/21.362 ms. |

First runs exposed proxy initialization during loopback tests and a missing browser binary. Loopback HTTP probes now ignore ambient proxy settings. The successful runs used the EON_TEST_CHROMIUM binary override. Synthetic WebRTC inputs exercised the dashboard, permissions, consent revocation, reconnect, authentication and two viewport sizes. Long-duration soak, physical capture and robot playback remain unverified.

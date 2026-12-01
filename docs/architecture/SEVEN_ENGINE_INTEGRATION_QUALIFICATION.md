# Seven-engine interaction acceptance

1 December 2026 · Implementation on `main` · [`4e42d55fbdc22edc220e0e4be2c030b1d961d0b1`](https://github.com/Ovic-Labs/EON/commit/4e42d55fbdc22edc220e0e4be2c030b1d961d0b1)

The clean installed wheel returned ERS `model_unvalidated`, EMS `available`, HBU `explain`, ERE `explain`, PSE `professional`, SIE `completed` and ERG “I hear that this is difficult. Open the setup screen.” The request included an explicit self-report and host-approved text. EMS encrypted backup restoration, deletion and scoped retrieval, ERE strategy selection, PSE profiles, SIE interruption/timeouts, ERG bounded output and HBU request grammar are covered by the engine suite.

Python 3.11 and 3.12 each passed 248 tests with one module skipped and one warning. The matrix omits Playwright from its Python environment. The dedicated Chromium job passed all three browser tests with simulated media. Lint, formatting, ERS mypy, pip-audit, CPU container checks and clean wheel and source installation jobs passed. [ERS CI 46571621089](https://github.com/Ovic-Labs/EON/actions/runs/46571621089).

## Historical evidence through 29 November

28 November 2026 · Unified SDK 0.2.1 · Locally tested implementation `8dd4e94535641309509d48bfd89ccbc540e60aff` · Upstream base `97496b753f877c212f7f05d6a72092e1b98231d1`.

A clean `ovic-eon` installation executed `eon-sdk-check` outside the source directory. The fixture supplied an explicit self-report and a setup request. HBU proposed explain, EMS made the confirmed preference available, ERE selected explain, PSE selected professional delivery, SIE completed the authorized turn and ERG returned “I hear that this is difficult. Open the setup screen.” ERS returned `model_unvalidated`.

The host confirms the interpretation and binds each session to one user. ERS does not persist the transcript or turn the self-report into an inferred emotion label. The engine tests cover scoped memory, clarification, interruption and stale authorization. The runtime facade lives in `src/ovic_eon/interaction.py`; the installed fixture in `src/ovic_eon/check.py`.

Status: COMPLETE for this deterministic interaction. Timing and recovery for simultaneous live camera, microphone and robot playback require OEM acceptance. See the [test report](../quality/COMPLETE_TEST_QUALIFICATION_REPORT.md).

The concurrent regression ran eight independent SDK sessions. All seven output keys, ERS abstention, memory availability, requested strategy, profile, session completion and response content were checked for each. Both clean unified installation formats passed the shipped CLI.

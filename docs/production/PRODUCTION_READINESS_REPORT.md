# Production readiness

1 December 2026 · Implementation on `main` · [`4e42d55fbdc22edc220e0e4be2c030b1d961d0b1`](https://github.com/Ovic-Labs/EON/commit/4e42d55fbdc22edc220e0e4be2c030b1d961d0b1)

**PUBLISHED ENGINEERING QUALIFICATION.** Python 3.11 and 3.12 each passed 248 tests with one module skipped and one warning. The matrix omits Playwright from its Python environment. The dedicated Chromium job passed all three browser tests with simulated media. Lint, formatting, ERS mypy, pip-audit, CPU container checks and clean wheel and source installation jobs passed. [ERS CI 46571621089](https://github.com/Ovic-Labs/EON/actions/runs/46571621089).

The runner launched the image with its default command, restricted networking to container loopback, verified the non-root runtime, waited for /health, checked /ready, required HTTP 401 at /api/models and stopped the container. The host still needs staging TLS, operator credentials, observability, encrypted persistence and a restore and rollback rehearsal.

Commercial dataset rights, independent ERS evaluation and physical acceptance remain blocked.

## Historical evidence through 29 November

28 November 2026 · Unified SDK 0.2.1 · Locally tested implementation `8dd4e94535641309509d48bfd89ccbc540e60aff` · Upstream base `97496b753f877c212f7f05d6a72092e1b98231d1`.

| Gate | Decision | Outstanding evidence |
| --- | --- | --- |
| Engineering | Integrated for local evaluation | Run branch-tip matrix and target-host acceptance. |
| Testing | Partial | 239 tests passed on each of Python 3.11 and 3.12, including browser and ML paths. Eight wheel and source pairs passed separate installation checks. Remote CI remains pending. |
| Scientific | Blocked | No cleared empirical corpus or independently validated weights. |
| Responsible operation | Partial | Baseline abstention and scoped memory verified. Deployment identity, consent collection and deletion workflows remain host responsibilities. |
| Security and reliability | Partial | Strict role parsing tested. A local advisory scan covered 31 pinned runtime dependencies. Private alert review, image scanning, staging restore and long-duration soak remain outstanding. |
| Hardware | Blocked | Software simulator passed. No real device run. |

**Release disposition: NOT READY for production.** The evaluation SDK may be used for controlled integration with its documented baseline limitations. No versioned release or external deployment was performed. The [release checklist](FINAL_RELEASE_CHECKLIST.md) defines evidence needed to revisit the decision.

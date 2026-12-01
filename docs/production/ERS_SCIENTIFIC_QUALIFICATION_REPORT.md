# ERS scientific qualification decision

1 December 2026. Baseline `1614e1fe3d03ba7c2f348ae90871cfba52949d39`. Tested implementation `3b97dd0551fbbfb167a3ceafbb6fd20b9728e333`.

**BLOCKED for scientific and commercial recognition claims.** No approved independent facial, speech or paired audiovisual holdout was available. No empirical model accuracy, macro-F1, weighted F1, calibration or subgroup estimate exists from this execution. A target of 99.89% accuracy or a project minimum of 0.40 macro-F1 is not an observed result. Hold v0.2.2.

| Requirement | Status | Evidence or release dependency |
|---|---|---|
| Participant split, repeatability and leakage controls | PASS | Reordered-input regression, disjoint participants and recording/content overlap checks |
| Artifact integrity and CPU inference | PASS | Manifest-bound facial and speech weights ran with CPUExecutionProvider. Wrong-digest and tensor-contract tests use the existing production loader |
| Metric arithmetic, uncertainty handling and report output | PASS | Fixtures exercise weighted F1, abstentions, Brier/ECE, confusion matrix and deterministic split membership. Training/export regression writes JSON and Markdown |
| Missing, corrupt or low-quality inputs and fusion fallback | PASS for software contracts | Empty/corrupt images, silent audio, missing or ineligible modalities and withheld classification have fixture coverage |
| Dataset approval for OEM use | BLOCKED | [Register and acquisition procedure](ERS_DATASET_LICENSE_REGISTER.md). No dataset or experimental subject media were downloaded |
| Facial, speech and fused accuracy, class imbalance and uncertainty in the target population | BLOCKED | Requires independent annotated, rights-cleared observations and a frozen protocol |
| Real-world calibration, OOD, noise, lighting, occlusion and subgroups | BLOCKED | Requires approved representative and shifted-domain samples, sufficient participant counts and subgroup permissions |
| Target robot CPU and sensor-to-response latency | NOT TESTED | No OEM hardware available. Local graph measurements below |
| Release | BLOCKED | No stable tag or commercial validation approval |

## CPU measurements

Zero-tensor graph execution on x86-64, Python 3.12.14, ONNX Runtime 1.32.0, one CPU thread. The weights are the existing synthetic baselines.

| Model | SHA-256 | Calls | p50 ms | p95 ms | p99 ms | Process CPU s |
|---|---|---:|---:|---:|---:|---:|
| Facial | 0e8955c5187b2b9f69f9638e005b09abdbb1412951024e535fdefef48cc7d81b | 1000 | 0.012804 | 0.0202205 | 0.0863855 | 0.015408 |
| Speech | c5c8538e69d6f66e4724a7ca118b61c3c3e39686ba6adb53443bcb099fc0b0a2 | 1000 | 0.006332 | 0.0086595 | 0.0551898 | 0.008069 |

[Machine-readable measurements](ERS_CPU_BENCHMARK.json) · [Benchmark source](../../examples/ers_cpu_qualification.py)

## Test evidence

Local full suite: 251 passed and 3 Chromium launch failures because the browser executable was absent. Two external deprecation warnings concerned AnyIO and Starlette. The focused scientific, integrity, quality and fusion suite passed 68 tests. Ruff passed and mypy checked 105 ERS source files. Both hosted Python matrix jobs passed 251 tests with one skipped browser module and one warning each. The separate Chromium job passed all three browser tests with simulated media. See the exact implementation [CI run](https://github.com/Ovic-Labs/EON/actions/runs/46633381862). [Commands and interpretation](ERS_EVALUATION_METHODOLOGY.md)

Two fresh processes independently ran the 15-stage synthetic training fixture. Both exported identical ONNX artifact hashes, archive hashes, split counts, aggregate and per-class metrics, calibration metrics and confusion matrices. Both records remained unvalidated. To reproduce, run the test_complete_15_stage_pipeline_with_real_training pytest node twice with distinct --basetemp directories and compare their holdout/evaluation.json files.

These software checks do not evaluate a person’s internal emotional state. Both weights retain their unvalidated status.

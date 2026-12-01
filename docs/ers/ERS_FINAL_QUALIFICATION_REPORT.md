# ERS qualification decision

1 December 2026 · Implementation on `main` · [`4e42d55fbdc22edc220e0e4be2c030b1d961d0b1`](https://github.com/Ovic-Labs/EON/commit/4e42d55fbdc22edc220e0e4be2c030b1d961d0b1)

The committed facial and speech ONNX files still match the two hashes recorded below. The loader now parses and executes the same bytes it hashes, disables runtime telemetry before creating the CPU session, and rejects external initializer weights outside the artifact digest. Holdout inference reuses the verified session and its digest. No independent data was evaluated. Accuracy, macro-F1, per-class precision and recall, calibration, subgroup performance and field coverage remain unmeasured for all three modalities including fusion.

RAVDESS has a separate commercial licensing route. AffectNet’s May 2024 academic license limits use to noncommercial research and education. CREMA-D publishes ODbL and DbCL terms. OEM redistribution and participant permissions remain unresolved. The RAF-DB publisher page timed out during this check. No corpus was acquired. [AffectNet academic use license](https://mohammadmahoor.com/wp-content/uploads/2024/06/AffectNet-Agreement-v2.1-10May2024.pdf) · [RAVDESS publisher](https://smartlaboratory.org/resources/speech-song-database-ravdess/) · [CREMA-D terms](https://github.com/CheyneyComputerScience/CREMA-D#license).

## Historical evidence through 29 November

28 November 2026 · Unified SDK 0.2.1 · Locally tested implementation `8dd4e94535641309509d48bfd89ccbc540e60aff` · Upstream base `97496b753f877c212f7f05d6a72092e1b98231d1`.

`sha256sum packages/ers/models/*.onnx` produced these artifact fingerprints.

| Model | SHA-256 | Validated | Commercial use |
| --- | --- | --- | --- |
| Facial synthetic baseline | 0e8955c5187b2b9f69f9638e005b09abdbb1412951024e535fdefef48cc7d81b | false | false |
| Speech synthetic baseline | c5c8538e69d6f66e4724a7ca118b61c3c3e39686ba6adb53443bcb099fc0b0a2 | false | false |

No empirical training run or held-out facial, vocal or fused prediction experiment took place. Accuracy, macro-F1, calibration, subgroup results, coverage and field reliability remain unmeasured. The project threshold of 0.40 macro-F1 and the 99.89% accuracy target have no passing result.

The evaluation fix counts withheld classifications against ground-truth recall. In the regression fixture, one correct output and three abstentions for four neutral examples yield support 4, recall 0.25 and F1 0.40. These are arithmetic test expectations. For empirical acceptance, freeze the corpus, partition by participant and recording, train on training subjects, calibrate on validation subjects, and evaluate once on reserved test subjects. Report per-class counts including abstentions, calibration, failure cases and exact artifact hashes.

Status: BLOCKED pending approved data, independent holdouts, signed evaluation records and model-use clearance. See [data provenance](DATASET_LICENSING_AND_PROVENANCE.md).

Both artifact fingerprints above were recomputed. The unchanged tensor-contract rejection test passed with ONNX Runtime 1.32.0 on Python 3.12. Both full suites passed including subject leakage, abstention, pinned-record, signing-key revocation and inventory regressions. No new empirical training or calibration took place.

# ERS scientific qualification protocol

Decision owner: OVIC Labs. Freeze this protocol, label dictionary, data rights, partitions, preprocessing, model hashes and thresholds before revealing holdout results. The intended endpoint is agreement with independently annotated observable expressions or vocal characteristics. Actor prompts, annotator votes and a participant's self-report are distinct reference standards.

| Track | Evaluation unit and comparison | Acceptance evidence |
|---|---|---|
| Facial expression | One preselected capture per event, grouped by participant and recording | Independent labels, quality/occlusion strata, support, coverage and confusion matrix |
| Speech expression | Utterance grouped by speaker and recording | Blinded ratings, language/accent, microphone and noise strata |
| Fusion | Synchronized facial and speech evidence from the same event | Compare fusion, face alone and speech alone on the identical paired holdout, plus modality-dropout runs |
| Confidence and uncertainty | Top-class score versus observed correctness | Validation-only threshold and temperature selection, held-out Brier score, ECE, reliability plot and participant-clustered intervals |
| Out of distribution | Separate speakers, sites, capture devices and unsupported expressions | Predeclared rejection threshold, false acceptance, coverage and degradation by condition |
| Missing or degraded sensors | Missing streams, invalid payloads, silence, illumination changes, occlusion and partial events | Contract-level fallback tests plus field-level coverage and failure rates |
| CPU | Separate graph execution and full sensor-to-observation latency | Exact SHA, CPU/provider, threads, warmup, sample count and p50/p95/p99 on target hardware |

The current minimum project metric gate includes macro-F1, accuracy and balanced accuracy of at least 0.40. This is an engineering release criterion. Determine OEM tolerances for false confident classifications, missing sensors and timing before evaluation. Reserve an independent dataset custodian and evaluator. Record exclusion counts and reasons before unblinding. If a holdout drives a model or threshold change, qualify the new revision on a new holdout.

See the [dataset register](ERS_DATASET_LICENSE_REGISTER.md), [run methodology](ERS_EVALUATION_METHODOLOGY.md) and [execution report](ERS_SCIENTIFIC_QUALIFICATION_REPORT.md).

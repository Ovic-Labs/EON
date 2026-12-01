# ERS evaluation methodology

The evaluation unit is a labeled event. Multiple frames from one performance share a recording group. Keep participants, recordings and duplicate content in a single partition. A checked archive digest identifies a particular release. Before constructing EvaluationSample arrays, the data custodian must recompute the hashes of the source members and verify the decoder and label mapping. A digest of supplied metadata alone cannot establish the lineage of a decoded array.

Use ModelTrainingPipeline.run_pipeline with dataset metadata, a pinned archive and inventory, and a matching model manifest. Each inventory row needs sample_id, subject_id, label, session_id and content_sha256 for scientific acceptance. Session IDs must identify recordings across the whole corpus. The partitioner sorts sample IDs, shuffles sorted participants with seed 42 and by default reserves 10% of subjects for validation and 20% for testing, subject to integer rounding. Inspect actual counts and per-class support. Fit normalization, model weights and other learned parameters on training data. Fit temperature on validation data. The existing holdout path uses the verified ONNX session on CPU.

After run_pipeline returns, use `pipeline.save_evaluation(Path("run-001"))` with a new directory to write evaluation.json and evaluation.md for a completed holdout. The method raises if the current run has no holdout result. Report files include per-class results, aggregate metrics and validation status. JSON also records the threshold, hashes, dataset and software versions, split counts and effective configuration. Keep the approved private inventory and source revision with each result. Run timestamps and execution proofs vary between runs.

Accuracy uses all ground-truth observations. An abstention counts against recall and accuracy. Macro-F1 averages over the declared class list, including unsupported classes at zero. Weighted F1 weights unrounded class F1 by support. Coverage is classified observations divided by all observations. The Markdown confusion matrix contains an explicit abstention column. JSON preserves the existing square classified matrix and adds abstentions_by_class. ECE bins the maximum class score across all inputs; multiclass Brier score sums squared errors across classes before averaging samples. A confidence score requires independent calibration evidence before probability interpretation.

For target qualification, report participant-level bootstrap intervals and stratum support. Collect compatible labels for OOD and sensor degradation, predefine perturbation severities and restrict subgroup reporting to approved attributes and adequate sample sizes. These analyses require an annotated corpus and are outstanding.

## Reproduction from the repository root

Install the ERS development, ML and live extras. The executable checks used in this run were:

```sh
python -m pytest -q packages/ers/tests
PYTHONPATH=packages/ers/src python examples/ers_cpu_qualification.py
```

The CPU benchmark uses the repository manifests, one CPU thread, 20 warmups and 1,000 timed graph calls per modality. The tensor is all zeros. Timings exclude model loading, media capture, decoding, feature extraction, fusion and playback. The benchmark records process CPU time and does not generate recognition accuracy.

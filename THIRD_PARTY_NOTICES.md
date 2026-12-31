# Dependency and model notices

The local packages retain OVIC Labs' all-rights-reserved notice. Public availability does not grant redistribution rights. Procedural fixtures are internal engineering assets. Their separate manifests prohibit redistribution. No human dataset is included.

Use scripts/inventory.py with local builds to generate component records for review. Python's optional processing dependencies include NumPy, SciPy, PyAV, SoundFile, CFFI and jsonschema. The private offline cache preserves original wheels and embedded notices. Do not redistribute the cache. Native FFmpeg, libsndfile, numerical runtimes, transitive licenses and codec obligations require review before external distribution. No external runtime dependency is declared by the Node ESM package. Compilers, TypeScript, npm tooling and Python build utilities remain separate. C++ uses system bcrypt on Windows and requires OpenSSL on other, unqualified hosts. No compiler redistributables included. Inventory metadata alone does not clear legal rights.

## Optional local model attribution

| Artifact | SHA-256 | Upstream evidence |
|---|---|---|
| face_detection_yunet_2023mar.onnx | 8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4 | [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet), MIT, WIDER Face benchmark |
| facial_expression_recognition_mobilefacenet_2022july.onnx | 4f61307602fc089ce20488a31d4e4614e3c9753a7d6c41578c854858b183e1a9 | [MobileFaceNet FER](https://github.com/opencv/opencv_zoo/tree/main/models/facial_expression_recognition), folder README declares Apache 2.0. RAF-DB evaluation does not establish full training provenance. |
| superb-er.onnx | 158cff05806c3e99a949414da4fa199051534dc1ef0fcaf361d6244571f54f7d | [ONNX export](https://huggingface.co/onnx-community/wav2vec2-base-superb-er-ONNX/tree/e2191e9e8b692c19c7d96e2a1d789ab1df5b7259), [SUPERB ER](https://huggingface.co/superb/wav2vec2-base-superb-er), Apache 2.0 metadata, IEMOCAP |

Upstream license declarations and file integrity do not establish full training consent, distribution rights in every jurisdiction, performance, calibration or approval for a particular use. No new training was performed. Human-data enrollment, independent evaluation and release gates remain closed. Synthetic EON3 classifiers remain isolated in the explicit test harness.

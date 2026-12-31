# OVIC EON

**OVIC Labs** · Local processing of facial and acoustic signals · Consent-based memory

EON lets developers inspect the cues a model detected in a recording, see when the evidence was too weak to interpret, and choose whether to retain an observation for later review.

This public repository contains the project overview and community guidelines. OVIC Labs maintains the implementation separately. This checkout does not include runnable software, model weights, datasets or research reports.

## How EON works

| Component | What it does | What the operator controls |
| --- | --- | --- |
| **Emotion Recognition System (ERS)** | Processes images, audio and video on a local CPU. Reports model scores, signal quality and reasons for abstaining. | Select the input, start or stop capture, and inspect individual observations. |
| **Emotional Memory System (EMS)** | Associates authorized observations with their source, timestamp and uncertainty. Supports retrieval, expiry and deletion. | Choose what to save, who may retrieve it and how long it may be kept. |

### Example workflow

1. **Capture.** In the local preview, an operator starts live audio or selects an authorized recording. Live and recorded audio share the same processing pipeline.
2. **Check the signal.** ERS checks for speech and audio quality before interpreting a segment. Silence is insufficient evidence for a classification.
3. **Inspect the decision.** The preview shows scores alongside the model status and uncertainty. A category can have the highest score while still falling below the decision threshold.
4. **Choose whether to save.** Saving to EMS is off by default. When configured, the operator can review a selected observation before submitting it for an authorization check.

## How to interpret results

The current models are experimental. A facial movement or a change in vocal delivery can have many causes. Scores describe model outputs and do not establish what someone feels. A score of 0.8 should not be read as an 80% chance of a person's emotional state.

Use only media you have permission to process. Do not use these estimates for diagnosis, identity verification, employment decisions or other consequential judgments about people.

## Project information

- [Contributing](CONTRIBUTING.md) covers corrections and public discussion.
- [Security](SECURITY.md) explains how to handle sensitive findings.
- [Code of conduct](CODE_OF_CONDUCT.md) sets expectations for participation.
- [License](LICENSE) describes the rights reserved by OVIC Labs.

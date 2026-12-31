<div align="center">

**OVIC LABS**

# OVIC EON

**Local analysis of facial expressions and vocal delivery, with optional memory**

[Architecture](#architecture) · [Recognition](#emotion-recognition-system) · [Memory](#emotional-memory-system) · [Interpreting results](#interpreting-results) · [Project information](#project-information)

</div>

OVIC EON helps developers trace a model’s decision from a live stream or recording back to the evidence. A reviewer can see which signals were usable, why a label was accepted or withheld, and whether the observation was saved.

The **Emotion Recognition System (ERS)** analyzes observable cues on a local CPU. The **Emotional Memory System (EMS)** lets authorized applications retain selected observations with their source, timing and uncertainty. ERS can run independently, with saving switched off.

> **Repository scope** · This is the public overview of OVIC Labs’ engineering preview. The implementation is private. This repository contains no runnable software, model weights, datasets or research reports.

## Architecture

The local preview separates analysis from storage. An operator can inspect a result without creating a memory. Only an explicit save request sends an eligible observation to EMS.

```mermaid
flowchart LR
    A["Live or recorded<br/>media"] --> B["ERS<br/>Signal analysis"]
    B --> C["Local preview<br/>Review evidence"]
    C -.->|Save| D["EMS<br/>Access checks"]
    D -->|Allowed| E[("Memory<br/>store")]
    classDef ers fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef ems fill:#ccfbf1,stroke:#0f766e,color:#134e4a
    classDef neutral fill:#f1f5f9,stroke:#64748b,color:#0f172a
    class A,C neutral
    class B ers
    class D,E ems
```

| Layer | Responsibility | What the operator can inspect |
| --- | --- | --- |
| Local preview | Start or stop capture, select a file and submit a request | Device state, input details, processing time and session history |
| ERS | Check signal quality, run available models and compare observations | Per-input scores, model status, timing, disagreement and reasons for abstaining |
| Review | Offer a successful result for a limited time when EMS is configured | Selected estimate, source information and save status |
| EMS | Check authorization, prevent duplicate writes and enforce retention | Permitted records, their origins and their lifecycle |

## Emotion Recognition System

ERS checks whether the input is usable before interpreting a model score. It preserves the evidence from each input so a reviewer can see why a combined result was accepted or withheld.

```mermaid
flowchart TD
    A["Audio"] --> B["Speech activity<br/>and signal quality"]
    C["Image or camera"] --> D["Face detection<br/>and alignment"]
    E["Video"] --> F["Frame sampling<br/>and visual analysis"]
    B --> G["Assess each input independently"]
    D --> G
    F --> G
    G -->|Usable observations| H["Compare timestamps<br/>and accepted labels"]
    G -->|None usable| I["Explain missing evidence<br/>or processing errors"]
    H -->|Consistent| J["Show estimate and<br/>contributing inputs"]
    H -->|Conflict or timing mismatch| K["Withhold combined label<br/>and show the reason"]
    classDef ers fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef neutral fill:#f1f5f9,stroke:#64748b,color:#0f172a
    class A,B,C,D,E,F,I,K neutral
    class G,H,J ers
```

### Input modes

| Input | Processing and decision rules |
| --- | --- |
| **Live microphone** | Analyzes two-second windows one second apart. The preview marks a cue as consistent only when consecutive usable windows agree under the same configuration. A gap or interruption breaks the comparison. |
| **Recorded audio** | Uses the same acoustic pipeline as live capture. It converts audio to 16 kHz mono and checks duration, silence, clipping, speech activity and signal quality before inference. |
| **Image and webcam** | Locates and aligns the facial region before estimating expression cues. A failed detection or unusable alignment can leave the image without a label. |
| **Video** | Tracks sampled frames, accepted observations and label changes. A sequence needs at least two samples, with every sample accepted and the same label throughout, to contribute a video label. |
| **Combined inputs** | Compares accepted labels over overlapping time intervals. A missing input can leave a partial result. Conflicting labels or non-overlapping observations prevent a shared estimate. |

### Reading a decision

A model can rank one category first and still abstain. The preview checks both the **leading score** and its **gap over the runner-up**. With the default settings, the leading score must reach **0.50** and the gap must reach **0.10**. These are configurable decision rules. They do not measure accuracy.

For example, a leading score of **0.4382** falls below the minimum even if every other category scores lower. The reviewer can inspect the scores and the reason for abstention without treating the leading category as an accepted observation.

## Emotional Memory System

EMS distinguishes temporary review from persistent storage. With the optional connection enabled, a successful preview result is available for selection for **up to 60 seconds**. That window limits when a save can be requested. A stored record follows a separate retention policy.

```mermaid
flowchart TD
    A["Eligible ERS observation"] --> B{"Save requested?"}
    B -->|No| C["Review expires<br/>No memory created"]
    B -->|Yes| D{"Save authorized?"}
    D -->|No| E["Decline the request"]
    D -->|Yes| F["Check the source event<br/>for repeat delivery"]
    F -->|Already saved| G["Return existing record status"]
    F -->|New event| H[("Store observation<br/>with uncertainty")]
    H --> I["Authorized retrieval"]
    H --> J["Expiry or deletion"]
    classDef ems fill:#ccfbf1,stroke:#0f766e,color:#134e4a
    classDef neutral fill:#f1f5f9,stroke:#64748b,color:#0f172a
    class A,B,C,E,G,I,J neutral
    class D,F,H ems
```

### What a memory preserves

- **Origin.** A source reference, timestamps and model information connect a record to the observation that produced it. The preview transfers the estimate and metadata without sending the original recording, image or video to EMS.
- **Uncertainty.** The default policy rejects uncertain estimates. The preview integration requires explicit permission to retain them and keeps the uncertainty attached to the record.
- **Context.** Authorized queries can use time windows, sessions, interactions and episodes to locate related observations. A repeated delivery of the same event does not create a second independent memory.
- **Lifecycle.** Retention controls, deletion requests and audit records govern stored observations. Recovery uses backup and deletion history together to avoid restoring records that were erased.

The local service encrypts record contents and backup images. Some database metadata can remain visible, so the host also needs restricted file access and encrypted storage.

## Interpreting results

| Preview outcome | What it means |
| --- | --- |
| **Estimate available** | The observation passed the configured checks. The score is uncalibrated. |
| **Partial result** | Some requested inputs contributed evidence. Inspect the excluded inputs before interpreting the result. |
| **Insufficient evidence** | The system withheld the label. Silence, interrupted speech, a weak score or inconsistent observations can cause this outcome. |
| **Model unavailable** | A required model could not run. This says nothing about the person or recording. |
| **Processing error** | The request encountered a technical failure. Review the input and runtime diagnostics. |

The preview models are experimental. A person’s facial movements and vocal delivery can have many explanations. **EON cannot establish a person’s internal emotional state.** Agreement between models does not establish certainty. Use only authorized media and avoid clinical, employment, identity or other consequential decisions about individuals.

## Project information

OVIC Labs maintains this page for technical review and public discussion. Please keep contributions text-only and omit personal information, recordings and private implementation details.

[Contributing](CONTRIBUTING.md) · [Security and private reporting](SECURITY.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [License](LICENSE)

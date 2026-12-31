# Security and privacy

Do not disclose vulnerabilities or personal data in public issues, pull requests or discussions.

If GitHub shows **Report a vulnerability** under this repository’s **Security** tab, use that private form. Otherwise, contact OVIC Labs through an established private channel. If you have no private channel, request one from a maintainer without describing the finding publicly.

Include the affected component and version if known, the impact and the smallest safe reproduction using generated inputs. Remove credentials, device identifiers, personal media, transcripts, private paths and account details.

If you accidentally publish a credential, revoke it immediately and contact the maintainer privately to arrange removal.

# Local SDK threat analysis

Assume untrusted media, timestamps and files. The embedding application, local code, enrollment pins, OS, private roots and installed dependencies are trusted. The packaged SDK has no network service. The optional source preview listens only on loopback. Restrict it to a trusted single-user machine. Do not proxy or tunnel it. Residual priority is a review decision, independent of scanner severity.

|Boundary and attack|Impact|Implemented mitigation and test|Residual priority and owner|
|---|---|---|---|
|Path traversal, links, spoofed MIME|Read unrelated files or reach wrong decoder|File.open resolves a trusted root, rejects links and reserved names, compares handle identity and checks known signatures. test_spoof and media runtime tests|High if directory writable by others. Host must isolate roots and prevent races.|
|Malformed or compressed media, oversized dimensions, noisy streams|Native crash or resource exhaustion|Encoded budget, header checks, format gates, decoded bounds, context deadline and queue limits. test_processing, test_limits, test_corrupt, test_budget|High for hostile traffic. Host needs sandboxed decoding and process quotas. No native interrupt guarantee.|
|Manifest substitution, hostile weights|Wrong or executable model|Catalog pins raw fixture manifests and weights, rejects links, checks metadata. EON3 data parser verifies digest and dimensions. test_trust, test_catalog, network probes|High if source or supplied pins compromised. Owner controls installation and read-only ACLs. No signed provenance.|
|Malformed JSON or config, invalid timestamps|Unsafe interpretation or ordering|Bounded wire parser, duplicate and nonfinite rejection, schemas, monotonic checks. test_profile, test_schemas and fusion suites|Medium. Host must supply correct capture epoch and source grouping.|
|Concurrent submissions, cancellation, stale history|Unavailable service or misleading evidence|One-flight worker, bounded sessions, deadline checks and shutdown tests in test_operations, developer.cpp and sdk.test.mjs|Medium. Caller must join workers and discard stale client-side data.|
|Sensitive logs, retained results, filesystem replacement|Disclosure or unintended deletion|Generated IDs, redacted default profiles, explicit receipt deletion, private directory assumption. test_retention, test_admission, test_abstention_and_redaction|High where ACLs or backups unmanaged. Data owner controls retention and copies.|
|Unapproved training or misuse of scores|Unauthorized use, unsupported claims|Versioned snapshots, consent and license checks, calibration flags and abstention. test_data and test_engine|High. Owner review required before human use. SDK cannot prove authorization.|
|Tampered build inputs, secrets, poisoned packages|Code execution at installation|Lock checks, hashes, offline consumer checks, advisory and secret scans. See .github/workflows/security.yml|High pending hosted CI and independent review. Toolchain, bundled libraries and registry remain trusted.|

# Processing and deletion

Use only generated local fixtures with the supplied profiles. No human corpus or external processing approval exists. No uploads, identity matching or demographic inference. Never use estimates for consequential decisions, clinical judgments or claims about internal feelings.

|Data|Default lifecycle|Operator control|
|---|---|---|
|Raw files, frames, PCM|Caller-owned, no automatic storage. retain_inputs false.|Keep inputs in a private approved root. Destroy caller copies separately.|
|Features and evidence|Request memory and bounded temporal cache. Caller retains any returned objects.|Await session.stop(), close worker and release downstream references. This cannot wipe allocator memory.|
|Results|Memory. Batch save explicitly creates an external file.|For SDK-owned files use eon_ers.retention.ResultStore on an existing, private, stable root. persist(rows) returns an in-process key. delete(key) checks ownership, identity and SHA-256. temporary(rows) removes on context exit.|
|Diagnostics|Profile log_level filters stderr. redact true. No raw input required.|Control sink ACLs and expiry. Output evidence and caller IDs may still be sensitive.|
|Datasets|Only explicit SQLite publication. Stored provenance, splits, annotations, config and checksums.|Restrict registry access, backups and exports. Withdraw affected versions from use and manage deletion under the owner’s policy.|
|Model artifacts|Explicit installation only. Read-only enrolled references.|Unload or stop then remove owner-controlled installations and copies according to license.|

test_retention exercises normal cleanup, interrupted iteration, unknown receipt and modified-file refusal. Failures propagate. Receipt tracking ends on process exit. Crashes can leave files and require owner cleanup. No secure erasure, backup purge, protection against concurrent directory mutation, or autonomous retention scheduler is implied.

Registry.publish accepts optional governance metadata with purpose, jurisdiction, retention, withdrawal and annotation_source strings. Supplied records must be complete. test_registry reopens the immutable snapshot. Legacy records can omit these additions. Before any human intake, require documented provenance, consent authority, jurisdiction and institutional limits, annotation rights, version, withdrawal process and expiry review. No registry field alone establishes permission.

# Local processing controls

Use synthetic engineering fixtures only. No human processing approval, identity recognition, reidentification, cross-session linking, protected attribute inference or psychological assessment. Never use these outputs to decide employment, credit, policing, clinical care or other consequential matters. Patterns in observable inputs cannot establish internal experience.

The multimodal SDK uses the media limits and pinned local loader. Keep artifacts in an operator-controlled read-only directory. Authenticate trusted pins separately. Metadata checks do not attest an external prediction. The host controls source authorization, process isolation, permissions and stable file roots. Treat preprocessed objects as trusted application data. Restrict uploads to bounded bytes or rooted File. Native decoders and blocking iterators need external resource isolation for adversarial workloads.

No temporary media files, telemetry or persistent input retention. The base runtime rejects retain_inputs=true. Python buffers admitted bytes only for processing. Queues retain accepted inputs until consumed or cancelled. Stop sessions, close SDKs and release caller-owned buffers, reports and futures. No secure zeroization guarantee for managed memory. Derived evidence may itself be sensitive. Python masks source IDs by default. Logs contain lifecycle data only. Error reports use fixed codes. Keep exceptions, reports and diagnostic traces private.

# Local security boundary

No automatic downloads, telemetry, dynamic plugins or shell commands from profiles. Registry and media roots must be stable and access-controlled. Use bounded regular files and independent trusted pins. A writable parent directory can undermine path checks. Model descriptors and user-provided prepared results are not authenticated by JSON validation. Host quotas must cover native decoding, caller buffers and concurrent sessions.

Raw inputs are never retained by policy after processing. Stop sessions to release buffers. JSONL persistence is explicit, exclusive-create and caller-managed. On Windows use directory ACLs. No guaranteed memory erasure. Keep user identifiers out of filenames, example data and logs. See data policy. No identity linking, protected-attribute inference or consequential decisions about people. Synthetic fixtures are not suitable for personal media.

The release gate reads archives without extracting them, checks member types and names, licenses, schema lock, package versions, wheel CRC and npm integrity metadata. Build only from trusted sources. Verify independently distributed SHA-256 checksums before installation. Review transitive license terms before considering distribution. The repository license reserves all rights.

## SDK dataset policy

### Collection and retention
Process only material approved for the specific purpose, modality and population. The core SDK does not acquire devices. Preview capture requires explicit permission and uses local processing. Do not put samples, identifying filenames, annotations, paths or private databases in source control, ordinary logs or public issues.

Default retention of raw inputs is zero. Base retain_inputs remains disabled. The caller owns original media and returned arrays, must limit their lifetime and must not assume memory is securely erased. Explicit Registry(path) selects persistent metadata storage. Use a protected application directory and an approved retention schedule, or a memory-only database for disposable review. Store only opaque references. Review free-text fields and small aggregate cells before disclosure.

### Licensing and consent
For every proposed dataset, record authoritative source, version, digest, collection method, demographics and gaps, annotation protocol, license and commercial, research, derivative and redistribution restrictions. Verify participant consent scope, authority, expiration, withdrawal procedure and permitted destinations against the actual source records. Obtain review before recording authorized. Public accessibility conveys no approval. Store legal evidence separately under access control. Technical checks validate references and status only. Approve codec builds, redistribution obligations and patent exposure separately before delivery.

### Temporary storage and deletion
The built-in decoders consume checked file handles or memory. No media staging is required. Trusted extensions may use workers.scratch under a private caller-approved root. It uses TemporaryDirectory and cleans on normal or exceptional context exit. Restrict parent ACLs and sweep abandoned directories after crashes. SQLite may create journals alongside the private database. Use encrypted storage with restricted backup access.

On withdrawal or expiry, stop admission, cancel affected jobs and revoke resolver access. Identify affected versions via consent references. Retire affected snapshots, cached outputs, derivatives and backups under the approved schedule. Rebuild permitted versions in a fresh registry from authorized sources. Close and remove the retired database and journals under the organization's deletion procedure. Do not edit published rows in place. Verify removal and retain only nonidentifying audit evidence. The dataset registry has no background deletion service.

### Operational security
Never supply untrusted code, file roots or database locations. Use stable roots free of hostile writers. File checks reject absolute paths, traversal, Windows devices, links, reparse points and nonregular files. Check opened handle identity and enforce encoded size. Decoder-specific limits reduce amplification risk. Native parser vulnerabilities, changing files, process-wide memory pressure and blocking I/O require isolation, restricted egress, monitoring and hard host quotas before hostile deployments. Use synthetic data for regression tests.

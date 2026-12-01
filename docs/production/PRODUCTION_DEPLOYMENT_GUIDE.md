# Staging deployment and rollback

1 December 2026 · Implementation on `main` · [`4e42d55fbdc22edc220e0e4be2c030b1d961d0b1`](https://github.com/Ovic-Labs/EON/commit/4e42d55fbdc22edc220e0e4be2c030b1d961d0b1)

The runner launched the image with its default command, restricted networking to container loopback, verified the non-root runtime, waited for /health, checked /ready, required HTTP 401 at /api/models and stopped the container. The host still needs staging TLS, operator credentials, observability, encrypted persistence and a restore and rollback rehearsal. [ERS CI 46571621089](https://github.com/Ovic-Labs/EON/actions/runs/46571621089).

## Historical evidence through 29 November

28 November 2026 · Unified SDK 0.2.1 · Locally tested implementation `8dd4e94535641309509d48bfd89ccbc540e60aff` · Upstream base `97496b753f877c212f7f05d6a72092e1b98231d1`.

The repository provides an ERS service container and a TLS reverse proxy. The remaining six engines run in the host Python process. The Compose runtime declares a read-only API filesystem, a temporary filesystem, CPU and memory limits, a health check and a restart policy.

1. Stage an isolated host with Docker Compose, an operator-owned hostname, and matching TLS material under `deploy/certs/`. Provision `EON_ERS_API_AUTH=true` and the authorized bootstrap configuration through the host secret manager. Keep values out of shell history, diagnostic archives and rendered Compose output.
2. Run `docker compose config --quiet`, then `docker compose build` and `docker compose up -d` in staging. Inspect `docker compose ps`. Verify TLS, readiness through the proxy, unauthenticated denial, and a least-privileged authenticated request. Perform a session disconnect and reconnect with a fresh consent reference.
3. Track failed auth, queue limits, latency percentiles, error counts and abstentions separately. Confirm alert delivery before enabling traffic. Do not export raw media, preferences, keys or personal identifiers as metrics labels.
4. Back up the host-owned EMS database using SQLite online backup with separate key custody. Restore to an isolated directory, verify authorized memory access, retention and deletion. Preserve a copy of the prior application image and compatible database snapshot.
5. On failure stop routing new sessions, terminate playback and drain the old host. Restore the previously tested image and compatible database if schema rollback is required. Re-run health, authorization and consent checks before reopening traffic.

Compose credential propagation was corrected. Container tools and a TLS staging host were unavailable here. Commands in this runbook await end-to-end staging execution. Status: BLOCKED for production deployment acceptance.

An independently approved validation record must be pinned in the deployment environment. Use the canonical digest from ModelValidationRecord.qualification_digest() on the independently reviewed record. Set EON_ERS_FACIAL_VALIDATION_SHA256, EON_ERS_SPEECH_VALIDATION_SHA256 or EON_ERS_TEXT_VALIDATION_SHA256 for the applicable modality. Leave pins unset for bundled synthetic models. Set pins before starting the process and protect environment configuration from model-bundle writers. Registry activation additionally requires a trusted signing-key registry and signed execution proof linked to the same model, artifact and dataset. A signature records execution. Independent metric review and commercial clearance are separate release gates.

A host-local Uvicorn TLS service passed certificate verification and authenticated/unauthenticated API checks. This exercise used temporary key material and a loopback address. The nginx/Compose image, staging host backups, monitoring, restore and rollback still require separate acceptance.

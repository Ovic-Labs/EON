# OVIC EON Emotional Memory System

Install storage with `python -m pip install "./ems/python[storage]"`. Back up existing databases before opening with new software. See the [API contract](schemas/ems-api-v1.json).

## Using the transient Python API

From the repository root install with `python -m pip install ./ems/python` in an isolated Python 3.11+ environment. The caller provides a trusted authorization decision, opaque context and ERS response bytes. This example consumes the existing preview contract without reading media or changing ERS.

```python
from eon_ems import EMS, Context, Grant

engine = EMS()


def receive(response_bytes: bytes, context: Context, grant: Grant):
    result = engine.ingest(response_bytes, context, grant=grant)
    if result["error"]:
        return result["error"]["code"]
    return result["candidate"]
```

The default policy rejects uncertain estimates. The caller can still inspect the authorized normalized event in the operation result. The transient engine has no write or deletion API.

## Local checks

Use the repository development dependencies, Python SDK environment, CMake and a C++20 compiler. The existing root npm lock provides TypeScript, Ajv and ajv-formats. Run npm ci --ignore-scripts at the root if dependencies are absent. Commands below use Windows PowerShell and Ninja. The cross-language test requires the replay and native records from the preceding steps.

```powershell
$env:PYTHONPATH = "$PWD\ems\python\src"
python ems/tools/generate.py --check
python -m pytest ems/tests -q
python -m mypy --strict ems/python/src ems/examples ems/tools
ruff check ems
python ems/examples/replay.py
cmake -S ems/cpp -B build/ems/cpp -G Ninja -DCMAKE_CXX_COMPILER=clang++
cmake --build build/ems/cpp
ctest --test-dir build/ems/cpp --output-on-failure
python ems/tools/verify_native.py build/ems/cpp/ems_contract.exe
npm.cmd --prefix ems/typescript run build
npm.cmd --prefix ems/typescript test
```

For the separate real ERS check, prepare the [local engineering inputs and models](../CONTRIBUTING.md), start the preview on 127.0.0.1:8765, then run `python ems/examples/live.py`. This sends the existing generated speech, silence and public reference derivatives to the local service. The integration check is opt-in. No user media or devices are needed. Rebuild generated files after an approved schema change with `python ems/tools/generate.py`. Keep the ERS release version independent.

Run `python -m pytest ems/storage_tests ems/memory_tests ems/intelligence_tests ems/api_tests` and `python ems/tools/public_api.py --check`. Start with [the ungranted local template](examples/serve.local.json). Check [role ceilings](python/src/eon_ems/public/auth.py).

# Service identity and configuration

Every request including health requires a single `Authorization: Bearer <token>` header. Use independent random credentials, for example 32 random bytes encoded as unpadded URL-safe Base64. The host accepts ASCII letters, digits, underscores and hyphens, length 32–128. Credentials expire at an integer UTC Unix timestamp in seconds. A credential maps to one identity, role, session and interaction. Consent must be explicitly true. Identity and scope tokens are opaque, 1–64 alphanumerics, underscores or hyphens. Review, diagnostics retention and deletion default off. Role ceilings still apply.

Principal and Directory are host only. Principal.issue creates a trusted grant. Supply 1–128 unique identities and tokens. Directory.replace atomically rotates the list for subsequent authentications and preserves rolling rate buckets for retained identities. In-flight requests can finish. The launcher reads configuration at startup. Rotate environment credentials by restarting with the new environment, same protected database key and create false. The service also accepts rotatable credential files. No OAuth provider or central EON issuer was present.

## Host file

Use the development template and add an absolute database path. It deliberately starts without consent or a usable expiry. The JSON root uses version "1". No credentials belong in JSON.

| Field | Rule |
|---|---|
| database, create | Absolute private path, create false by default. Creation is exclusive |
| ttl | Required retention seconds, 1–31536000 |
| port | Default 8785, 0 for OS assignment, maximum 65535 |
| cert, key_file | TLS certificate chain and private key file. Use a certificate covering IP 127.0.0.1 |
| development | Default false. True permits local HTTP without TLS |
| timeout_s | Admission deadline and socket timeout 1–60 seconds, default 10 |
| rpm | Per-identity rolling 60-second budget, 1–60000, default 300 |
| allow_uncertain | Default false. Formation also needs review permission. Pattern policy is separate |
| principals | Each entry needs identity, role, session, interaction, consent, expires and exactly one of token_env or token_file. Optional booleans review, delete, diagnostics |

Supply EMS_STORAGE_KEY as 32 random bytes encoded in hex, exclusively on the server. The host reads each principal's bearer token from its named environment variable or absolute local file. Never reuse storage keys as credentials. Use an external secret store or private process environment. Authenticate callers outside EMS before provisioning grants. Use role ceilings and separate stores and keys per tenant.

# EMS local service operations

## Start and restrict

The supported boundary here is one supervisor, one local service on 127.0.0.1 and one encrypted SQLite store per tenant. Use a separate least-privilege account and private directories on an encrypted local volume. Protect the database, journals, staging area, snapshot, deletion ledger, logs, issuer files and all parent directories using host ACLs. SQLite metadata such as timestamps, opaque identifiers and categories can be visible. EMS encrypts record payloads and backup images. It does not encrypt every SQLite page. Do not forward the port, place the database on a share or accept browser credentials.

Install the storage extra above. The example is deliberately ungranted. Supply authorized interaction scopes and expirations, absolute local paths and a host-trusted TLS certificate covering IP 127.0.0.1. Keep development false. Require TLS 1.2 or newer. Inject EMS_STORAGE_KEY as the same protected 32-byte hex secret on every restart. Maintain access to that secret separately from snapshots. A changed key cannot open existing data.

Run `ems serve <host-config.json>`. Use create true only for initial exclusive provisioning, then set it false before the next launch. The service prints its bound URL after storage checks. Verify it with a separate scoped client configured for its own bearer token, URL and certificate trust. A valid URL alone is insufficient for readiness. Use Ctrl+C for controlled shutdown. The host drains pending input and waits for admitted work. Stop new traffic before a planned restart. Exit 2 indicates a startup/configuration problem. Exit 1 indicates an unexpected end including a maintenance stop. Avoid automatic restart loops on invalid configuration or integrity failure.

## Rotate access

- Version 1 host JSON is limited to 128 KiB. Each principal takes exactly one of `token_env` and `token_file`. Keep tokens independent from the storage key. Use at least 32 random bytes encoded as unpadded URL-safe Base64. Never put the secret itself in JSON or process arguments.
- For file rotation use an absolute regular local file, 32–128 token characters with at most one trailing line ending. Direct symlinks and UNC paths are refused. Parent paths must remain trusted. Write a protected neighboring file and atomically replace the old one. Never truncate the active file during normal rotation.
- The launcher resolves all entries each maintenance cycle, nominally one second plus work. Identity, scope, expiration, permissions, TLS chain and environment references remain startup configuration. Restart for changes to those fields. The same identity retains its rolling quota across in-process rotation. In-flight work may complete. Test the new credential and verify rejection of the previous one. A missing, malformed or duplicate credential revokes the directory and stops the launcher. Resolve the issuer problem before restart. No zero-downtime guarantee applies.
- Preserve launcher logs in a restricted sink with separate host retention and rotation. Keep only required status, identity and correlation metadata. Do not collect raw headers or request bodies. Access logs leave the process via standard logging. SQLite audit rows age out through maintenance after at most the shorter of the applicable configured interval and one day.

## Observe and respond

All routes under `/api/v1/ems/` require authentication. Probe `health/live` for handler availability and `health/ready` for usable storage. A transient maintenance storage failure suspends data access with 503 while liveness remains callable. Successful maintenance reopens admission. Three consecutive transient failures or one permanent maintenance failure stop the launcher. A stuck operating system I/O call may still delay a cycle. Have an external watchdog alert on stale progress.

Operator `diagnostics` adds runtime counters and storage_usage. Counters are local to one process and snapshots may be concurrent. A missing counter has no recorded occurrence. Monitor maintenance_age_s, maintenance_failed, pending, active, peak, overload, transport_errors, admission_timeout, http_503, queue_timeouts, retries and wait_us. handler_us sums handler durations recorded on prepared replies before network delivery. It excludes time reading headers and cannot establish successful delivery. The diagnostics call itself is in flight. Readiness runs database checks, so avoid tight polling.

The server allows 16 concurrent connection workers, one exchange per connection. Excess connections close. A shared deadline covers TLS, headers and body. Writes after admission have their own socket timeout. The local store serializes audited operations in arrival order with at most 16 participants including the active worker. A waiting ticket gets three SQLite timeout intervals plus 30 ms. Actual lock acquisition gets up to three attempts. Use bounded backoff on transient failures. Never retry authorization errors blindly. Client disconnect does not roll back committed writes. Retry the exact ERS delivery, inspect versioned updates first and reconcile volatile notifications through authoritative reads.

## Erasure and disaster recovery

Before restricting a source, retain its EMS **event** ID in the protected operator erasure ledger for the life of every relevant backup. Include pending restrictions. Never substitute the memory ID or the source ERS request ID. Protect ledger completeness and access independently. A lost request acknowledgment can be recovered by reissuing request_deletion with the same memory ID and authorized scope while the restricted memory still exists. Record the receipt and execute deletion. Check deletion_status by receipt after completion. Pending requests may also be enumerated by the trusted storage host through pending_deletions. They are not automatically executed on restart. Audit records, tombstones and receipts expire.

1. Quiesce traffic. Check storage health, available staging space and memory. Run `db.backup(new_absolute_path)` under trusted host control. Snapshots are bounded to 128 MiB of SQLite pages before encryption. Verification and serialization hold the writer slot. Retire snapshots on schedule. Securely dispose of private staging artifacts after an interrupted restore.
2. On incident, isolate the damaged host, preserve evidence subject to retention and retrieve an authenticated snapshot, key and complete ledger. If deletion history is incomplete, quarantine the snapshot. Never restore by copying a stale database directly into service.
3. Call `SQLiteStore.restore(archive, fresh_path, key, ttl=seconds, erased_event_ids=ledger)`. Staging authenticates the archive, reconciles expirations and erasures, checks the SQLite layout and references, verifies event signatures and reads encrypted episode, core history, decision and insight payloads before provisioning the fresh target. These checks cannot establish the origin of an ERS observation, full historical completeness or detect all rollback scenarios.
4. Check health, scoped surviving records, absence of erased source and derivatives, and pending deletions. Reconcile with the authoritative event source under current consent before cutover. Close the recovered store, change the host path with create false, start and probe readiness. Quarantine failed targets. Do not switch back to a pre-erasure copy. Recovery point depends on backup frequency and replay coverage. Set and rehearse site-specific recovery targets before deployment.

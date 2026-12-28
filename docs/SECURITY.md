# MEDIA FORGE — Phase 2 Security Findings

## Controls implemented and tested

| Control | Implementation | Test / evidence |
|---------|----------------|-----------------|
| Authentication | Opaque session tokens (hashed, TTL, revocation) or API token; Argon2 password hashes; admin bootstrapped only from environment | `test_auth.py`; login screenshot |
| Authorization | Every private route requires `require_auth`; health/login public; anonymous access to projects/engines/downloads returns 401 | `test_auth.py`, `test_session_cannot_download_other_assets_without_credentials` |
| Session handling | Server-side token hash, expiry, logout revocation; reused revoked token rejected | `test_login_me_logout` |
| Secret handling | No credentials in source or frontend; environment only; `.env` not committed | config review |
| Upload validation | Extension allowlist + magic bytes + size cap + project quota; ffprobe rejection of undecodable media; content-addressed storage | `test_upload_security.py`, `test_assets.py` |
| Path traversal | Filenames reduced to their basename; storage keys must resolve under the storage root; user filenames never reach the filesystem | `test_path_traversal_filename_is_sanitized`, storage unit test |
| Malicious/malformed files | Truncated MP4, header-only fake MP4, zero-byte, HTML-as-MP4, ZIP/EXE rejected (415/422) | `test_upload_security.py` |
| Command execution | All adapters use argv lists with `shell=False`, minimal environment, timeouts, cancellation, optional RLIMIT_AS; no user input reaches argv except validated enums and resolved paths | adapter review, timeout tests |
| Workflow safety | AI plan validated against an operation allowlist and required nodes; dataflow rebuilt canonically; model output cannot introduce files or commands | `test_planner.py` |
| Job isolation | Unique per-job workdirs; atomic claim prevents double execution; outputs validated before registration | `test_job_reliability.py` |
| Audit trail | Job events, worker id, claim time, workflow node states and job links retained | workflow/job reads |
| Retention deletion | Dry-run and approval-gated apply only | `test_retention.py` |

## Findings during Phase 2

1. **SQLite ignored `SELECT ... FOR UPDATE`** (found by the concurrency test):
   two workers could claim the same job and delete each other's work directory,
   producing a false `validation_failed`. Fixed with an atomic conditional UPDATE
   (`WHERE state='queued'`); concurrency test now passes on SQLite and the same
   statement is atomic on PostgreSQL.
2. **Stale browser token trapped the UI in an error banner** instead of showing
   the login screen. Fixed: a 401 clears the token and requires login.
3. **Filename path segments were stored in `original_name`** while the storage
   key was safe. Fixed by reducing the stored name to its basename.
4. **Probe failures previously registered a "registered" asset**; now a media
   upload that cannot be probed is rejected (422) and removed if unreferenced.

## O5 security minimum (28 December 2026)

The review order O5 is now implemented: boot-time fail-closed enforcement, rate
limiting, upload malware scanning with recorded outcomes, signed expiring
download URLs (local HMAC and S3 SigV4) and OIDC verification. Full detail, the
23-test evidence and the limits: `docs/SECURITY_MINIMUM_O5.md`.

## Remaining security gaps (not claimed as done)

- **Real providers unverified**: no ClamAV daemon is installed in this sandbox
  (protocol verified against an in-process clamd-speaking server), S3 is
  verified against an emulator (moto), and no real identity provider was run.
- **Rate-limit store is in-process**: several API workers need a shared store
  (Redis) or the limit is per-process, not per-client.
- CSRF is not applicable to header-token auth, but must be addressed before any
  cookie-based session mode.
- Media sandboxing beyond per-job directories is not implemented.
- Memory limits default off because RLIMIT_AS can break Chrome's virtual address
  space; production should enforce container memory limits.

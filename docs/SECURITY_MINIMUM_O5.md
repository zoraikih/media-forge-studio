# O5 — Security Minimum (implemented 28 December 2026)

Status: **implemented and tested, with the limits stated at the end.**
Scope of the order: the security minimum is required **before any exposure**
(public deployment, multi-user, external storage), not before Phase 3 planning.
This document records what is actually enforced, how it is verified, and what is
still unverified against a real provider.

## What the product now enforces

### 1. Boot-time refusal (fail closed)

`Settings.ensure_deployment_safety()` runs at process start. Outside `dev` and
`test` environments a process that would serve traffic without the minimum
**refuses to start**:

| Condition | Refusal |
|---|---|
| `MEDIAFORGE_RATE_LIMIT_ENABLED` false | `RuntimeError` |
| storage backend `s3` without a bucket | `RuntimeError` |
| storage backend `local` without `MEDIAFORGE_SIGNED_URL_SECRET` | `RuntimeError` |
| `MEDIAFORGE_MALWARE_SCAN_MODE=off` | `RuntimeError` |

A misconfigured process therefore cannot quietly serve traffic; it dies at boot.

### 2. Rate limiting (token bucket, pure ASGI)

`app/core/ratelimit.py` — per-identity token bucket as pure ASGI middleware, so
SSE streams and downloads pass through untouched (only response headers are
annotated). Defaults: 120 requests / 60 s window, burst 20. Health and other
exempt paths are configurable. `429` responses carry `RateLimit-Limit`,
`RateLimit-Remaining`, `RateLimit-Reset` and `Retry-After`. Identity is the
client IP, or the first `X-Forwarded-For` entry when
`MEDIAFORGE_RATE_LIMIT_TRUST_PROXY` is true (reverse-proxy deployments).
Posture is reported by `GET /api/v1/system/security`.

### 3. Malware scanning on upload

`app/services/malware.py` — the scan runs **before the bytes are written** to
storage; the outcome is stored in the asset metadata (`malware_scan`), so an
artifact always records the scan it actually received.

Modes:

| Mode | Behaviour |
|---|---|
| `off` | never scans; recorded as `off` (refused at boot outside dev/test) |
| `if_available` (default) | clamd INSTREAM when a daemon answers, otherwise the heuristic scanner with `assurance: limited` and the degradation recorded |
| `required` | fails closed with `503 malware_scanner_unavailable` unless a full-assurance engine answered |

An infected upload is rejected with `422 malware_detected`; the heuristic
engine is never allowed to satisfy the `required` policy.

### 4. Signed, expiring download URLs

`app/services/signed_urls.py` — one-asset capabilities with a bounded expiry
(default 900 s, maximum 86400 s, minimum 60 s; the S3 ceiling is the provider
limit). Two backends, both real:

- **local**: HMAC-SHA256 over `asset_id:expires` with the configured secret;
  verified in constant time (`hmac.compare_digest`), expiry and window
  enforced, scope bound to the exact asset.
- **s3**: a real SigV4 presigned GET issued by the storage adapter.

`POST /api/v1/assets/{id}/signed-url` mints the URL; `GET
/api/v1/assets/{id}/download` accepts either credentials or a valid unexpired
signature for that exact asset.

### 5. OIDC / external identity

`app/services/oidc.py` — JWT bearer verification against the IdP JWKS endpoint
(RS256 by default, algorithm allowlist enforced), `iss` and `aud` checked,
expiry enforced, username mapped from a configurable claim, admin role mapped
from a configurable role claim. `MEDIAFORGE_AUTH_MODE=oidc` requires an HTTPS
issuer (or an explicit JWKS URL) and **does not fall back to the static token**
unless `MEDIAFORGE_OIDC_ALLOW_STATIC_TOKEN` is set deliberately.

## Verification (evidence)

`evidence/phase2d_o5/o5_tests.txt` — `pytest -v tests/test_security_o5.py`:
**23 passed**. Every assertion runs the real code path:

- rate limiting: burst-then-refill, `429` with headers, exempt paths, prod
  refusal to boot, posture reporting;
- OIDC: real JWKS served over HTTP with generated RSA keys; valid token
  accepted, bad audience / expired / tampered tokens rejected, no static-token
  fallback, federation alongside local tokens;
- malware: real clamd INSTREAM conversation over TCP (clean and infected),
  unreachable daemon reported as degraded rather than guessed, heuristic
  flags an embedded executable payload, infected upload rejected, recorded
  scan, `required` mode fails closed, `off` mode recorded as `off`;
- signed URLs: local signed download without credentials, tampering / wrong
  asset / expired / out-of-window rejected, expiry bounded; S3 presigned URL
  verified with an independent SigV4 check and downloaded.

## What is still NOT verified (do not read as done)

1. **No real ClamAV daemon is installed in this sandbox.** The INSTREAM
   protocol, degradation and fail-closed behaviour are verified against an
   in-process server that speaks the clamd protocol; the real engine, its
   version and its signature database remain unverified.
2. **S3 is verified against an emulator (moto), not a provider.** SigV4 signing
   and presign expiry bounds are real code paths; provider-specific behaviour
   (credential vending, object ownership, region quirks) is not.
3. **No real identity provider was run.** JWKS, RS256, `iss`/`aud` and role
   mapping are verified against a local JWKS server; Keycloak / Entra /
   Cognito-specific claims and clock skew at scale are not.
4. **The rate-limit store is in-process.** Correct for one API process; several
   API workers need a shared store (Redis) or the limit is per-process, not
   per-client. This limitation is stated rather than hidden.
5. **CSRF remains not applicable** to header-token auth and must be revisited
   before any cookie-based session mode.
6. **OIDC/O5 is not exercised by the delivered corpus.** The corpus runs on the
   closed localhost environment (token auth) as the verdict allows.

## Configuration reference (O5)

| Variable | Default | Meaning |
|---|---|---|
| `MEDIAFORGE_RATE_LIMIT_ENABLED` | `false` | required true outside dev/test |
| `MEDIAFORGE_RATE_LIMIT_REQUESTS` | `120` | requests per window |
| `MEDIAFORGE_RATE_LIMIT_WINDOW_SECONDS` | `60` | window |
| `MEDIAFORGE_RATE_LIMIT_BURST` | `20` | bucket capacity |
| `MEDIAFORGE_RATE_LIMIT_EXEMPT_PATHS` | health/docs | paths not counted |
| `MEDIAFORGE_RATE_LIMIT_TRUST_PROXY` | `false` | honour `X-Forwarded-For` |
| `MEDIAFORGE_MALWARE_SCAN_MODE` | `if_available` | `off` refused outside dev/test |
| `MEDIAFORGE_MALWARE_HEURISTIC` | `true` | heuristic fallback |
| `MEDIAFORGE_CLAMAV_HOST` / `_PORT` | `127.0.0.1` / `3310` | clamd endpoint |
| `MEDIAFORGE_SIGNED_URL_SECRET` | unset | required for local backend |
| `MEDIAFORGE_SIGNED_URL_EXPIRY_SECONDS` | `900` | default URL lifetime |
| `MEDIAFORGE_SIGNED_URL_MAX_EXPIRY_SECONDS` | `86400` | ceiling |
| `MEDIAFORGE_AUTH_MODE` | `token` | `none` / `token` / `oidc` |
| `MEDIAFORGE_OIDC_ISSUER` / `_AUDIENCE` | unset | required for `oidc` |
| `MEDIAFORGE_OIDC_JWKS_URL` | derived | explicit JWKS endpoint |
| `MEDIAFORGE_OIDC_ALGORITHMS` | `RS256` | allowlist |
| `MEDIAFORGE_OIDC_ALLOW_STATIC_TOKEN` | `false` | deliberate fallback only |

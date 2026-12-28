# MEDIA FORGE — Phase 2 Architecture

**Status:** Phase 2 execution engine and first complete production workflow
delivered; stopped for review (no Phase 3 started).
**Scope:** the implemented control plane, the independent execution-engine
worker, the workflow orchestrator, the AI planner, single-user authentication,
the storage abstraction and the verified-versus-pending capability boundary.

## 1. Runtime topology (hybrid-ready, provider independent)

```
Browser (React 18 + TS + Vite, port 5173)
   │ /api proxy (dev) or same-origin static build (prod)
   ▼
FastAPI control plane (port 8000, /api/v1)
   │  SQLAlchemy 2 + Alembic         ── PostgreSQL (validated) / SQLite (dev)
   │  ObjectStorage interface        ── Local (default) / S3-compatible adapter
   │  Workflow orchestrator + planner
   └─ SSE (DB-polled) for job events

Execution engine: `python -m app.worker` (independent process)
   ├─ claims jobs atomically from the database queue
   ├─ engine adapters → subprocesses (no shell) with timeouts
   ├─ validates every output with ffprobe before registration
   └─ advances workflows and cleans per-job work directories
```

The frontend is a static Vite build and deploys independently. The worker runs
with the same `DATABASE_URL` and storage configuration as the API, so it can be
placed on a different host, a container, or a local machine (hybrid). Nothing
binds the system to one hosting provider; the only external service used in
Phase 2 is the platform LLM for planning (replaceable behind the planner
interface; the deterministic template planner works without it).

## 2. Layers

| Layer | Phase 2 implementation |
|-------|--------------------------|
| A — Web Studio | Command Center, workflow review/progress, preview/download, login, projects, assets, jobs, skills, settings |
| B — AI orchestration | `services/planner.py` (ZaiPlanner with schema/allowlist validation + template fallback), `services/workflows.py` |
| C — Execution engine | `app/worker.py` + `services/jobs.py` + adapters (FFmpeg, WhisperX, Remotion, Manim, auto-editor) |
| D — Storage | `ObjectStorage` abstraction (Local + S3 adapter), PostgreSQL/SQLite metadata, retention |

## 3. API contracts (versioned `/api/v1`)

Phase 1 contracts (projects, assets, jobs, engines, skills, health/meta) are
unchanged. Phase 2 adds:

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/auth/login` | Username/password → opaque session token (hashed at rest, TTL) |
| POST | `/auth/logout` | Revoke the current session |
| GET | `/auth/me` | Current identity (session or API token) |
| POST | `/projects/{id}/workflows/plan` | Prompt + asset → proposed structured workflow |
| GET | `/projects/{id}/workflows` | List workflows |
| GET | `/workflows/{id}` | Workflow with plan, node states and job links |
| POST | `/workflows/{id}/approve` / `reject` | Review gate |
| POST | `/workflows/{id}/execute` / `cancel` | Dispatch / cancel |
| POST | `/admin/retention/dry-run` / `apply` | Approval-gated retention cleanup |

Job kinds: `probe`, `extract_audio`, `concat`, `validate`, `transcribe`,
`render_narrated`, `render_intro`, `manim_render`, `auto_silence_cut`.
Every plan is validated against an allowlist of these operations before a
workflow can be created; planner-supplied filenames or operations are discarded
and the dataflow graph is rebuilt canonically.

## 4. Data model and migrations

Tables: `projects`, `assets`, `jobs`, `job_events`, `job_outputs`, `engines`,
`skills`, `users`, `sessions`, `workflows`.

- `2773f3e678c9_initial_schema` (Phase 1) and
  `421bebde2e76_phase2_users_sessions_workflows` (users, sessions, workflows,
  job workflow/node/worker columns) are the migration chain.
- Validated on **PostgreSQL** (pgserver): both revisions applied, 11 tables,
  API smoke test (create/list/upload/fetch/download) passed.
- SQLite remains supported for single-user development and the test suite.

Key Phase 2 semantics:
- Jobs carry `workflow_id`, `node_id`, `worker_id`, `claimed_at`; the claim is a
  conditional UPDATE (`WHERE state='queued'`), atomic on SQLite and PostgreSQL.
- Workflows store the plan (`nodes` with ops/params/inputs/deps) and a runtime
  `nodes` map with state, job id and validated outputs.
- Input references (`@node.index`, `source`) are resolved only from validated
  job outputs; nothing else can flow between nodes.

## 5. Authentication (single-user first, multi-user ready)

- Users table with Argon2 password hashes, roles (admin/editor/viewer) and
  active flag; sessions store SHA-256 token hashes with expiry and revocation.
- Bootstrap admin from `MEDIAFORGE_ADMIN_USERNAME` / `MEDIAFORGE_ADMIN_PASSWORD`
  (never hardcoded); the API token remains available for programmatic access.
- All private routes require a valid session or API token; health and login are
  public. SSE and media downloads accept a query token because browsers cannot
  set EventSource/video headers; the token is scoped to those endpoints.
- UI: login screen; a stale/invalid token clears and returns to login instead of
  trapping the user in an error screen.

## 6. Execution engine and reliability

- **Queue:** database-backed (`jobs.state = queued`), no broker required; the
  worker polls with an atomic claim. PostgreSQL and SQLite both supported.
- **Isolation:** every job gets `storage/jobs/<job_id>` as its working directory;
  two concurrent jobs cannot share files (tested with two workers and two jobs).
- **Limits:** per-job timeout (`timeout_s` override or `MEDIAFORGE_JOB_TIMEOUT_SECONDS`),
  optional RLIMIT_AS via `MEDIAFORGE_MEMORY_LIMIT_MB` (default off; production should
  use container memory limits for browser workloads).
- **Cancellation:** cooperative — the API registers a cancellation event; the
  adapter terminates the subprocess (SIGTERM, then SIGKILL after 5 s); the job
  ends `cancelled`, with work directories removed.
- **Validation gate:** media outputs are probed with ffprobe *before* being
  registered; an `validate` operation must report `valid: true` before the
  workflow can complete. A completed process is never treated as a valid
  deliverable.
- **Cleanup:** per-job directories are removed in `finally`, including on
  failure, timeout and cancellation (tested).
- **Traceability:** job events and workflow node states record every transition,
  including worker id and claim time; `recover_stale_jobs` requeues a crashed
  worker's in-flight jobs on restart.

## 7. Engine adapters (all independently testable)

| Adapter | Operations | Execution | Evidence |
|---------|-----------|-----------|----------|
| FFmpeg | probe, extract_audio, concat, validate | subprocess, no shell | unit + workflow + demo |
| WhisperX | transcribe | subprocess (`python -m app.engines.whisperx_job`) with pre-provisioned CTranslate2 model; wav2vec2 alignment when available, attention word timestamps as recorded fallback | Arabic ASR evaluation + workflow |
| Remotion | render_narrated, render_intro | self-contained Node project, Chrome Headless Shell, `--gl=swangle` | scenes + demo |
| Manim | manim_render | isolated venv (`venvs/manim`) | isolation evidence + adapter test |
| auto-editor | auto_silence_cut | subprocess | adapter test |

Skills remain metadata only and never execute.

## 8. Workflow: natural language to validated video

```
prompt + asset
  → planner (ZaiPlanner → glm-4-plus; template fallback)
  → plan validated (allowlist, deps, required nodes)
  → workflow state: proposed
  → user approves → approved
  → execute → orchestrator creates jobs when dependencies complete
  → worker executes: probe → extract_audio → transcribe → (render_intro) →
    render_narrated → concat → validate
  → workflow completed only if validate reports valid:true
  → preview + download (video, SRT, validation report)
```

The planner is real AI but constrained: only template, title, summary, language,
intro flag and the set of allowed operations are read from the model; the
execution graph is rebuilt canonically. The template planner is used when the
LLM is unavailable, and the workflow records which planner produced it.

## 9. Storage, quotas and retention

- `ObjectStorage` interface: `LocalStorage` (default) and `S3Storage` adapter
  (requires boto3 + bucket/credentials; **not verified in this environment**,
  marked pending provider validation).
- Content-addressed assets; upload validation (extension allowlist + magic
  bytes + size + project quota); media uploads that fail ffprobe are rejected
  (422) and removed if unreferenced.
- Retention: `MEDIAFORGE_RETENTION_DAYS` (default 0 = keep); dry-run and
  approval-gated apply delete expired output assets only.
- Backup/recovery: `scripts/backup.sh` documents `pg_dump` + object copy; restore
  procedure in the runbook (RPO 24 h, RTO 4 h targets, restore drill before
  release).

## 10. Verified vs pending (Phase 2)

| Capability | Status | Evidence |
|------------|--------|----------|
| PostgreSQL metadata + migrations | verified | `postgres_results.json` |
| Independent worker + atomic queue | verified | worker demo, concurrency tests |
| Workflow: AI plan → approval → validated video | verified | demo (26.9 s Arabic video, 7 nodes) |
| Single-user sessions + private routes | verified | auth tests + login screenshot |
| Malicious/malformed upload rejection | verified | `test_upload_security.py` |
| Timeout, cancellation, cleanup, concurrency | verified | `test_job_reliability.py` |
| Arabic transcription quality | verified | CER 0.045 / WER 0.171 (base, natural TTS) |
| Word-level timing (attention fallback) | verified integrity | monotonic, in-bounds, 35 words |
| wav2vec2 Arabic forced alignment | pending | HF model unavailable offline |
| Three.js multiple scenes + performance | verified | 4 scenes, 5 measured renders |
| Manim / Remotion isolation | verified | isolated venv + clean-env render |
| S3-compatible storage adapter | pending provider verification | code + interface only |
| Production GPU rendering | pending | software WebGL measured here |

## 11. Testing and evidence

- Backend: **73 pytest tests passed** (real FFmpeg/FFprobe, WhisperX, Remotion,
  Manim venv, auto-editor, PostgreSQL migration, auth, uploads, workflows,
  reliability).
- Frontend: **9 vitest tests passed**; production build passes.
- Demo: PostgreSQL + API + worker + studio; AI-planned Arabic workflow; final
  video 26.93 s, 818 KB, video+audio, full decode with no problems; 5 screenshots
  (login, command center, plan review, completed desktop, completed tablet).
- Performance: Three.js scenes 12.4–27.7 s wall / 7.2–12.4 s CPU / 858–938 MB peak
  RSS at 1080p (software WebGL); workflow stages 0.1 / 0.4 / 13.4 / 13.3 /
  52.4 / 7.4 / 1.4 s.

## 12. Deployment notes

- Production: `alembic upgrade head`, PostgreSQL, object storage, API behind TLS,
  worker as a separate service/container, secrets in the environment, Chrome
  Headless Shell bundled in the worker image, `--gl=swangle` unless ANGLE/EGL is
  available.
- Manim must run in its own environment (PyAV conflict with the ASR stack).
- WhisperX models are pre-provisioned from a ModelScope mirror because
  huggingface.co was rate-limited; pin models in the worker image.
- No infrastructure was purchased or committed in Phase 2.

## 13. Phase 2 correction — quality recovery (added)

The first workflow render was a static title card with one caption, a 2.997 s
A/V gap and a 125 kb/s video stream. The correction (smallest effective change,
architecture preserved) added:

- **Scenes in the plan:** canonical four water-cycle scenes with Arabic labels
  and narration cues, validated and timed from WhisperX word timestamps.
- **Phrase captions:** 6 cues from the small model (beam 5), Arabic punctuation,
  RTL rendering, safe bottom margins; timing method recorded.
- **A/V policy:** narration delayed by the silent intro, audio padded to the video
  length, 0.5 s fade on both streams; final diff 0.001 s.
- **Export profile:** CRF 18, medium preset, H.264 High, yuv420p, AAC 160k;
  SSIM vs the pre-concat sources 0.9999 (intro) / 0.9972 (narration).
- **19 automated quality gates** (`docs/QUALITY_GATES.md`): scenes, captions,
  Arabic presence, A/V, export profile, full decode, frame variation, caption
  rendering, font and integrity. A failed gate produces an explicit failed
  workflow; the original defective video fails five gates in the regression test.
- **Evidence:** 83 backend + 9 frontend tests pass; corrected demo 26.433 s with
  four scenes and 6 captions; original evidence preserved unchanged. See
  `docs/CORRECTION_REPORT.md`.

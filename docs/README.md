# MEDIA FORGE

**One Studio. Natural-Language Control. Multiple Production Engines. Real Outputs.**

MEDIA FORGE is a browser-first, AI-assisted media production studio. Phase 2
delivers the execution engine and the first complete vertical workflow: a
natural-language request becomes an AI-planned, user-approved workflow that
runs FFmpeg, WhisperX and Remotion (with an optional Three.js intro) on an
independent worker and produces a validated, downloadable video.

## Status

| Phase | State | Note |
|-------|-------|------|
| Phase 0 — Discovery and validation | Complete | Phase 0 report and evidence |
| Phase 1 — Foundation | Complete | 42 tests + decision record |
| Phase 2 — Execution engine and first workflow | **Complete (stop for review)** | 73 backend + 9 frontend tests, production demo |
| Phase 3+ | Not started | Requires approval |

## Phase 2 verified capabilities

| Capability | Evidence |
|------------|----------|
| PostgreSQL metadata + Alembic migrations (2 revisions) | `evidence/phase2/postgres_results.json` |
| Independent worker with atomic DB queue claim | worker demo log, concurrency test |
| AI planner → approval → orchestrator → validated video | `evidence/phase2/demo/` (26.9 s Arabic video) |
| Single-user sessions, Argon2, private routes | auth tests, login screenshot |
| Malicious/malformed upload rejection | `tests/test_upload_security.py` |
| Timeout, cancellation, cleanup, concurrent isolation | `tests/test_job_reliability.py` |
| Arabic ASR quality (base, natural TTS): CER 0.045 / WER 0.171 | `evidence/phase2/arabic_asr/` |
| Three.js: 4 scenes, 5 measured renders | `evidence/phase2/three/` |
| Manim / Remotion dependency isolation | `evidence/phase2/manim/` |
| Manim and auto-editor adapters execute for real | `tests/test_adapters.py` |

## Repository structure

```
backend/
  app/
    main.py                 FastAPI app
    core/                   config, logging, errors, security (sessions)
    db/                     models, engine/session
    schemas/                API contracts
    api/routers/            auth, admin, health, projects, assets, jobs, workflows, engines, skills
    services/               storage (local/S3), validation, events, cancellation,
                            jobs (runner/queue), workflows, planner, retention, auth
    engines/                base, FFmpeg, WhisperX, Remotion, Manim, auto-editor, registry
  alembic/                  initial + Phase 2 migrations
  tests/                    73 pytest tests (real engines)
frontend/
  src/                      shell, command center, workflow review/progress,
                            preview, login, projects, jobs, skills, settings
  tests/                    9 vitest tests
scripts/                    validators, demo, Postgres verification, backup
validation/                 Remotion project (Three.js scenes, narrated video), Manim scene
models/                     pre-provisioned WhisperX models
evidence/phase2/            tests, demo, Arabic ASR, Three.js, isolation, PostgreSQL
docs/                       ARCHITECTURE, SECURITY, PERFORMANCE, COSTS, BACKUP
```

## Run the production slice locally

```bash
cd backend
python3 -m pip install -r requirements.txt
export MEDIAFORGE_DATABASE_URL="sqlite:///./dev.db"   # or postgresql://...
export MEDIAFORGE_AUTH_MODE=token
export MEDIAFORGE_AUTH_TOKEN=dev-token
export MEDIAFORGE_ADMIN_USERNAME=admin
export MEDIAFORGE_ADMIN_PASSWORD=change-me
export MEDIAFORGE_STORAGE_ROOT=./data
export MEDIAFORGE_JOB_RUNNER_ENABLED=false            # worker executes jobs
python3 -m alembic upgrade head
python3 -m uvicorn app.main:app --port 8000 &          # API
python3 -m app.worker &                                # execution engine
cd ../frontend && npm install && npm run dev          # http://localhost:5173
```

Sign in with the admin credentials (or use the API token in Settings), then open
Command Center, choose the project and narration asset, plan a workflow, review
the plan, approve and execute. Progress and the final video preview appear on the
workflow page; downloads are available for video, SRT and validation report.

## Tests

```bash
cd backend && python3 -m pytest -c pytest.ini   # 73 tests
cd frontend && npm test                          # 9 tests
cd frontend && npm run build
```

## Known limitations (Phase 2)

- S3-compatible storage adapter is implemented but not verified against a
  provider (no credentials in this environment).
- Arabic wav2vec2 forced alignment is unavailable offline; word timestamps use
  the faster-whisper attention fallback (integrity verified, accuracy not
  benchmarked against human alignment).
- Production GPU rendering is not measured; software WebGL on CPU is the
  baseline.
- Rate limiting, OIDC, malware scanning and signed download URLs are pending
  (Phase 6).
- Memory limits default off; production should use container limits.
- Backups are documented, not scheduled.

## Next step

Phase 3 (production engine adapters at scale) requires approval of the Phase 2
review. Recommended first Phase 3 items: GPU/worker sizing from measured render
times, signed URLs, retention automation and the first additional workflow
template.

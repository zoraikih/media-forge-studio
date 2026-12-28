# MEDIA FORGE — Development Progress

## Phase 2 — Execution Engine and First Complete Workflow

**Date:** 27 December 2026
**Status:** Complete — stopped for review; no Phase 3 started
**Deliverables:** independent execution-engine worker, database queue,
workflow orchestrator, AI planner, single-user authentication, PostgreSQL
metadata, storage abstraction, retention/backup docs, adapters (FFmpeg,
WhisperX, Remotion, Manim, auto-editor), studio workflow UI, tests and demo.

### Implemented functionality

- **Execution engine:** `app/worker.py` runs independently, claims jobs with an
  atomic conditional UPDATE, executes adapters with timeouts/cancellation and
  validates outputs before registration; job workdirs are unique and cleaned.
- **Workflow orchestrator:** AI-planned or template plan, user approval, node
  jobs created when dependencies complete, workflow completion gated on
  ffprobe/decode validation, progress exposed via API and studio UI.
- **AI planner:** platform LLM (glm-4-plus) constrained to an operation
  allowlist and canonical dataflow; template fallback recorded when the LLM is
  unavailable.
- **Auth:** users/sessions, Argon2, single-user-first with roles for future
  multi-user; private routes enforced; stale tokens return to login.
- **Storage:** ObjectStorage interface, Local default, S3-compatible adapter
  (pending provider verification), quotas, retention dry-run/apply, backup script
  and restore runbook.
- **Adapters:** FFmpeg (probe/extract/concat/validate), WhisperX (transcribe with
  word timing and recorded alignment fallback), Remotion (narrated video +
  Three.js intro), Manim (isolated venv), auto-editor (silence cut).
- **Studio:** login, Command Center, workflow review/approval/progress,
  video preview and downloads, responsive tablet/desktop.

### Files (summary)

| Area | Paths |
|------|-------|
| Backend | `app/core`, `app/db`, `app/schemas`, `app/api/routers/{auth,admin,jobs,workflows,...}`, `app/services/{jobs,workflows,planner,auth,retention,storage}`, `app/engines/{base,ffmpeg,whisperx,whisperx_job,remotion,manim,auto_editor,registry}`, `app/worker.py`, `alembic/versions/421bebde2e76_phase2_*.py` |
| Tests | `backend/tests/**` (73 tests incl. auth, upload security, reliability, workflows, planner, retention, adapters) |
| Frontend | `src/pages/{Login,CommandCenter,WorkflowDetail}`, `src/App.tsx`, `src/api/*`, `src/components/Shell.tsx`, tests |
| Validation | Three.js scenes (`SolarSystemScene`, `MaterialScene`, `ParticlesScene`), `NarrationVideo`, Root |
| Scripts | `scripts/{run_phase2_demo.py,evaluate_arabic_asr.py,measure_three_scene.py,verify_postgres.py,backup.sh}` |
| Evidence | `evidence/phase2/{demo,arabic_asr,three,manim,postgres,tests}` |
| Docs | `docs/{ARCHITECTURE,SECURITY,PERFORMANCE,COSTS,BACKUP}.md` |

### Tests executed and results

| Suite | Result | Evidence |
|-------|--------|----------|
| Backend pytest | **73 passed** | `evidence/phase2/pytest_full.txt` |
| Frontend vitest | **9 passed** | `evidence/phase2/vitest.txt` |
| Frontend build | passed | `evidence/phase2/frontend_build.txt` |
| PostgreSQL migration + API smoke | PASS (11 tables) | `postgres_results.json` |
| Arabic ASR (base, natural TTS) | CER 0.045 / WER 0.171; 35 words monotonic/in bounds | `arabic_asr/results.json` |
| WhisperX transcription in workflow | 13.4 s, SRT + word timing | demo stage timings |
| Three.js (4 scenes + scale test) | 12.4–27.7 s wall, 858–938 MB peak RSS | `three/performance.json` |
| Manim isolation | venv PyAV 19.1.0 renders; API env PyAV 14.0.0 keeps ASR | `manim/results.json` |
| Remotion clean-env render | exit 0, 55 KB, no Python | `manim/results.json` |
| Upload security | truncated/fake/HTML/zero-byte/ZIP rejected; traversal sanitized | `tests/test_upload_security.py` |
| Timeout / cancel / concurrency | all PASS; atomic claim fix included | `tests/test_job_reliability.py` |
| Production demo | AI-planned Arabic workflow → 26.93 s validated video | `demo/demo_results.json`, screenshots |

### Production demonstration

- Environment: PostgreSQL (pgserver), API + independent worker, single-user auth.
- Prompt: "Create a 30-second Arabic educational video about the water cycle
  with Arabic captions and a 3D intro."
- Planner: AI (glm-4-plus), template `narrated_video`, 7 nodes.
- Stages: probe 0.1 s, extract_audio 0.4 s, transcribe 13.4 s, render_intro
  13.3 s, render_narrated 52.4 s, concat 7.4 s, validate 1.4 s.
- Deliverable: 26.93 s, 818 KB, video + audio, full decode rc 0, no problems.
- Screenshots: login, Command Center, plan review, completed desktop and tablet.

### Remaining limitations

1. S3 storage adapter is not verified against a real provider.
2. Arabic wav2vec2 alignment unavailable offline; attention fallback recorded.
3. GPU rendering unmeasured; CPU/software WebGL is the baseline.
4. Rate limiting, OIDC, malware scanning and signed URLs are pending.
5. Memory limits default off (container limits recommended).
6. Backups are documented, not scheduled.

### Cost implications

No purchases or commitments. Baseline self-hosted: ~$60–92/month without a
Remotion license, ~$160–192/month with the Automators minimum; storage for the
demo is under 1 MB per video and ~30 MB/hour at demo settings. AI planning uses
platform tokens (~500 per plan); the template planner is free. Details in
`docs/COSTS.md`.

### Next step

Stop for review. Phase 3 (production adapters at scale, GPU/worker sizing,
signed URLs, retention automation, additional workflow templates) begins only
after approval.

## Phase 1 — Foundation (complete)

Phase 1 delivered the FastAPI control plane, React studio, migrations, upload
validation, job lifecycle, FFmpeg adapter, Skills Registry and decision record.
Details in the Phase 1 PROGRESS and decision document. Superseded in Phase 2 by
the independent worker, workflow orchestrator and sessions.

## Phase 0 — Discovery (complete)

Engine feasibility validated (FFmpeg, Remotion, Manim, Three.js; ASR blocked at
model download and closed in Phase 1/2). Details in the Phase 0 report.

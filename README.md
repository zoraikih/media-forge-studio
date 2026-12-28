# MEDIA FORGE

**One Studio. Natural-Language Control. Multiple Production Engines. Real, Validated Outputs.**

> **بالعربية:** استوديو إنتاج وسائط يعمل في المتصفح: ترفع تعليقاً صوتياً وتصف ما تريد باللغة
> الطبيعية، فيخطّ النظام سير العمل، ينفّذه بمحركات حقيقية (WhisperX وRemotion وFFmpeg)، ثم
> يرفض التسليم إن سقط أي باب من بوابات الجودة الثلاث والعشرين. كل رقم في هذا المستودع مأخوذ
> من ملفات قياس تحت `evidence/`، لا من تقدير. هذا الموقع عرض وثائقي؛ تشغيل المنتج نفسه
> يحتاج خادماً (التعليمات أدناه).

MEDIA FORGE is a browser-first, AI-assisted media production studio. A natural-language
request becomes an AI-planned (or scene-pack-planned), user-approved workflow that runs on an
independent worker and produces a validated, downloadable video — measured before delivery:
stream/container correctness, A/V alignment, EBU R128 loudness, caption timing and per-word
confidence, render determinism, and a per-workflow cost ledger.

## Status (28 December 2026)

| Milestone | State | Evidence |
|-----------|-------|----------|
| Phase 0 — engine discovery | Complete | Phase 0 report |
| Phase 1 — foundation | Complete | 42 tests, decision record |
| Phase 2 — execution engine + first workflow | Complete | 26.9 s Arabic demo |
| Phase 2 correction (quality recovery) | Complete | 26.433 s corrected video, root-cause doc |
| Independent review (Madālā verdict) | Conditional acceptance | `docs/reports/MEDIA_FORGE_Independent_Review.pdf` |
| Review orders O1–O7 closure | Complete (incl. O5 security minimum) | `docs/CLOSURE_REPORT.md`, `evidence/phase2d_o5/` |
| 5-domain regression corpus | **Complete: 5 segments, 2 languages, 23/23 gates each, 5/5 negative controls caught** | `evidence/corpus_regression/`, `docs/QUALITY_COVERAGE_MATRIX.md` |
| Phase 3 | **Still gated** — opens only after a signed human review of one sample (verdict criterion #4) | `review.reviewed_by` is null on every artifact |

Key measured numbers (`evidence/corpus_regression/cost_ledger.json`):
136.234 s delivered for 784.16 s of measured machine time, ≈ $0.0266 →
**345 s and ≈ $0.0117 per delivered minute** on 2 vCPU / no GPU.

## What actually runs (the vertical slice)

```
upload (allowlist + magic bytes + malware scan, outcome recorded)
  → plan (registered SCENE_PACKS data, or AI planner constrained to an operation allowlist)
  → probe → extract_audio → transcribe (WhisperX small, word timestamps + probabilities)
  → render_intro (Three.js, optional) → render_narrated (Remotion scenes + phrase captions)
  → concat (loudnorm I=-23 LUFS, CRF 18, explicit A/V alignment policy)
  → validate (23 quality gates; any failure ⇒ the workflow fails loudly)
```

- **Scene packs are data, not code.** Five registered domains (water cycle, photosynthesis,
  solar system, rock cycle, states of matter) in Arabic and English; an unplanned domain is
  refused loudly (HTTP 422 `domain_not_planned`) — never silently templated (review order O1).
- **Captions carry trust.** Per-word probability, per-phrase confidence, a review threshold
  (0.72) and a needs-review queue; a domain lexicon corrects known ASR errors and records
  every correction (O2).
- **Gates are governed.** A new gate is admitted only if it closes an empty cell of the
  coverage matrix or replaces two (`docs/QUALITY_COVERAGE_MATRIX.md`). Two Arabic-demo gates
  were corrected in place to be language-aware (`caption_language`, `caption_font`);
  the count stayed 23 (O4).
- **Security minimum (O5):** boot-time fail-closed enforcement, rate limiting (pure-ASGI
  token bucket), upload malware scanning with the outcome recorded on the asset, signed
  expiring download URLs (local HMAC and S3 SigV4 presign), OIDC/JWKS verification —
  23 tests in `backend/tests/test_security_o5.py`. Honest limits: no real ClamAV daemon,
  S3 verified against an emulator, no real IdP, in-process rate-limit store.
- **Reproducibility (O6) and residual risk (O7)** are documented: bit-exact vs
  perceptually-stable scopes, double-still determinism probe, and a 11-risk register.

## Repository structure

```
backend/            FastAPI control plane, worker, engines, 102 pytest tests
  app/engines/      ffmpeg, whisperx (+job), remotion, manim, auto-editor, base
  app/services/     planner (SCENE_PACKS), workflows, validation, storage, auth,
                    ratelimit/malware/oidc/signed_urls (O5)
  tests/            unit + API + real-pipeline workflow tests
frontend/           React 18 + TS studio (command center, plan review, progress, preview)
validation/
  remotion/         Remotion project: water-cycle scenes, 8 corpus scene visuals, NarrationVideo
  manim/            Manim scene
  corpus/narration/ the five narration inputs + manifest (provenance recorded)
evidence/
  phase2/           demo, Arabic ASR quality, Three.js renders, PostgreSQL results
  phase2_correction/  original defective video + corrected demo + investigation
  phase2c_closure/  O1–O7 closure demo (video, refusals, negative control, ledger)
  phase2d_o5/       O5 security test output
  corpus_regression/  the 5-domain corpus: videos, SRTs, scene plans, validation
                      reports, negatives.json, o1_refusals.json, cost_ledger.json
docs/               architecture, security, coverage matrix, reproducibility, risks…
  reports/          the four phase reports (DOCX + PDF)
scripts/            demo runners, narration generation, corpus runner/aggregator
site/               this showcase site (static, deployed on Vercel)
```

The `models/` directory (the pre-provisioned faster-whisper-small model, ~464 MB) is not
committed; `backend/app/engines/whisperx.py` provisions it locally and fails loudly when
absent (`MEDIAFORGE_MODELS_DIR`).

## Run the production slice locally

```bash
cd backend
python3 -m pip install -r requirements.txt        # or: uv pip install -r requirements.txt
export MEDIAFORGE_ENV=prod                        # enforces the O5 minimum at boot
export MEDIAFORGE_DATABASE_URL="postgresql://…"   # or sqlite:///./dev.db
export MEDIAFORGE_AUTH_MODE=token
export MEDIAFORGE_AUTH_TOKEN=dev-token
export MEDIAFORGE_ADMIN_USERNAME=admin
export MEDIAFORGE_ADMIN_PASSWORD=change-me
export MEDIAFORGE_STORAGE_ROOT=./data
export MEDIAFORGE_RATE_LIMIT_ENABLED=true         # required outside dev/test
export MEDIAFORGE_SIGNED_URL_SECRET=change-me
export MEDIAFORGE_MALWARE_SCAN_MODE=if_available
export MEDIAFORGE_MODELS_DIR=/path/to/faster-whisper-small
export MEDIAFORGE_REMOTION_PROJECT_DIR=../validation/remotion
export MEDIAFORGE_JOB_RUNNER_ENABLED=false        # the worker executes jobs
python3 -m alembic upgrade head
python3 -m uvicorn app.main:app --port 8000 &     # API
python3 -m app.worker &                           # execution engine
cd ../frontend && npm install && npm run dev      # http://localhost:5173
```

Plan a workflow from the Command Center, review the proposed plan, approve, execute.
The workflow page shows per-node progress; the delivered artifacts are the video, the SRT,
the scene/caption JSON and the validation report. A failed gate means a failed workflow —
there is no silent pass.

Reproduce the corpus evidence:

```bash
venvs/backend/bin/python scripts/generate_corpus_narration.py   # narration inputs + manifest
venvs/backend/bin/python scripts/run_corpus_regression.py       # 5 segments + negative controls
venvs/backend/bin/python scripts/summarize_corpus.py            # cost ledger
```

## Tests

```bash
cd backend && python3 -m pytest -q        # 102 tests (unit + API + real pipeline + O5)
cd frontend && npm test && npm run build  # vitest + typecheck + production build
```

## Known limitations (stated, not hidden)

- The verdict's criterion #4 — a signed human review of one sample — is still open; no
  artifact may be published as "reviewed" until `review.reviewed_by` is recorded by a person.
- GPU rendering is unmeasured; all cost numbers are CPU-only and must not be read as
  capacity promises.
- O5 is verified against real code paths but not real providers (see `docs/SECURITY_MINIMUM_O5.md`).
- Word timestamps come from WhisperX attention (no wav2vec2 Arabic aligner offline);
  integrity verified, accuracy not benchmarked. Scene boundaries are cue-based and approximate.
- Narration audio is a user-supplied asset. The corpus Arabic narrations were synthesised with
  gTTS because the platform TTS voice measured unintelligible to the ASR model; provenance is
  recorded per file in `validation/corpus/narration/manifest.json`.
- This repository's site (`site/`) is a documentation showcase; the product itself needs the
  local stack above.

## Next step

Phase 3 stays blocked until the human review gate is signed. Recommended first Phase 3 items,
in the review's order: human sign-off on one sample, GPU capacity measurement, O5 against real
providers, then shared-store rate limiting for multi-worker APIs.

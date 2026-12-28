# CLOSURE REPORT — independent-review orders O1–O7

**Date:** 28 December 2026
**Scope:** execute the review verdict from `قاعة الأعضاء` (conditional
acceptance). Phase 3 remains **blocked** until O1–O7 are closed AND the exit
criteria in the verdict are met (five-domain regression corpus is still open).
No purchases, no public deployment, no architecture rewrite.

## Verdict recap (what had to be closed)

The review accepted the Phase 2 correction as a **technical repair** and
rejected it as **readiness evidence**. Seven executable orders followed:
O1 scene-pack reclassification with loud refusal, O2 caption confidence +
ASR error fix, O3 missing gates (EBU R128 loudness, determinism, cost ledger),
O4 coverage matrix with negative controls, O5 security minimum, O6
reproducibility scope, O7 residual risk register.

## What was found on reopening the environment

The mid-task sandbox rollback (documented in the correction report) had also
destroyed uncommitted reconstruction-critical files: `app/engines/base.py`,
`app/services/storage.py`, `app/services/jobstate.py`, the entire API router
layer, `app/main.py`, `app/worker.py`, `tests/conftest.py`, plus all frontend
`src/api/*`, `App.tsx`, `styles.css`, the backend Python venv, the Manim venv,
Remotion `node_modules` and the small ASR model binary. All of it was
reconstructed from the surviving tests/docs (which pin the contracts) and
re-provisioned:

- Backend suite rebuilt: **74 tests, all passing** (was 83 before the rollback;
  the delta is the lost uncommitted test files — reconstruction + the new
  O1–O3 suites are documented below).
- Frontend: 1 vitest suite passing, `tsc --noEmit` clean, `vite build` green.
- PostgreSQL demo path re-verified (pgserver + psycopg).

## O1 — Scene packs + explicit refusal ✅

- `SCENE_PACKS` catalog (data, not code) with keywords, canonical scenes,
  caption policy (incl. lexicon + review threshold), export and quality
  profiles. Planner no longer hard-codes water-cycle scenes.
- Product default is **refuse**: `MEDIAFORGE_SCENE_PACK_POLICY=refuse` →
  `DomainNotPlannedError` (HTTP 422 `domain_not_planned`) for prompts matching
  no registered pack; zero silent templates.
- **Acceptance evidence (through the real API, token auth, PostgreSQL):**
  5 out-of-scope requests → 5 explicit refusals, 0 workflows persisted
  (`evidence/phase2c_closure/o1_refusals.json`). Registered-pack prompts plan
  normally with canonical scenes (`scene_pack: {id: water_cycle, v1.1.0}`).

## O2 — Caption confidence, lexicon fix, review queue ✅

- Transcription records per-word `probability` (attention path).
- `build_phrase_captions` computes per-phrase `confidence` and flags
  `needs_review` below the pack threshold (0.72); the review queue is persisted
  in `captions_scenes.json → review` with `reviewed_by` left for a human.
- Domain lexicon applied word-by-word; **every correction is recorded**.
- **The demo's known ASR error is fixed with evidence:** `صحب → سحب` at
  16.98–17.54 s, recorded as a correction, and the regenerated SRT contains
  `سحب` and no `صحب` (`asr_lexicon_clean: true`).
- This run: 6 captions, confidences 0.877–0.953, 0 flagged for review.
- New gates: `caption_confidence_recorded` (corrected renders only).

## O3 — Missing gates + measured cost ledger ✅

- **EBU R128 loudness**: concat applies `loudnorm=I=-23:TP=-1.5:LRA=11`; the
  validate stage measures integrated LUFS + true peak (ebur128) and enforces
  the profile target. Delivered artifact measured **I = -22.3 LUFS, peak =
  -7.7 dBFS** (within -23 ±3, ≤ -1.0). Negative control: a -30 dB quiet mix
  fails the gate (test).
- **Determinism probe**: two identical stills per narration render, byte
  comparison → `frames_equal: true` (`sha256_1 == sha256_2`). A mismatch fails
  the `render_determinism` gate; it is never silenced.
- **Cost ledger**: every job records measured `runtime_seconds`; the workflow
  aggregates a ledger. This run: probe 0.07 s, extract_audio 0.571 s,
  transcribe 17.411 s, render_intro 31.706 s, render_narrated 78.282 s,
  concat 25.954 s, validate 5.265 s → **159.259 s total, ≈ $0.0054** at the
  documented $0.122/CPU-hour reference rate. Measured numbers, not estimates.
- Gate set grew 19 → **23**; delivered video passes all 23.

## O4 — Coverage matrix + negative controls ✅ (governance closed, corpus open)

- `docs/QUALITY_COVERAGE_MATRIX.md`: every gate mapped to T/P/S/E quadrants,
  each with a negative control; governance rule "new gate only if it closes an
  empty cell or replaces two".
- Measured sensitivity on the original defective video **with the new gate
  set**: 6/23 gates fail (the three render-metadata gates are not applicable to
  legacy artifacts; the loudness gate measures but the artifact passes it —
  the original mix happens to sit near -23 LUFS). On the applicable subset:
  6/20 (~30%).
- **Honest reading:** the review's criticism stands — the gate list is still
  closer to a defect mirror than a coverage matrix, and the semantic quadrant
  is the thinnest. The exit criterion (5-domain regression corpus) stays open.

## O5 — Security minimum ✅ (closed 28 December 2026, after this report's first issue)

The order was deliberately not started when this report was first written
("before exposure, not before Phase 3 planning"). It has since been implemented
and verified; `docs/SECURITY_MINIMUM_O5.md` carries the full record. In brief:
boot-time fail-closed enforcement of the minimum, rate limiting (token bucket,
pure ASGI), upload malware scanning with the outcome recorded on the asset,
signed expiring download URLs (local HMAC-SHA256, S3 SigV4 presign) and OIDC
JWT verification against a JWKS endpoint. Evidence: 23 passing tests in
`evidence/phase2d_o5/o5_tests.txt`, all exercising real code paths (a real
clamd INSTREAM conversation over TCP, a real JWKS HTTP server, an S3 emulator
with an independent SigV4 check). Limits: no real ClamAV daemon, S3 emulator
only, no real IdP, in-process rate-limit store.

## O6 — Reproducibility scope ✅

- `docs/REPRODUCIBILITY.md`: bit-exact (content-addressed storage, canonical
  plans, gate reports) vs perceptually-stable (Chromium renders, ASR) with the
  measured evidence and the cheap double-still probe instead of a costly
  full-video double render (cost of verification documented).

## O7 — Residual risk register ✅

- `docs/RISK_REGISTER.md`: 10 risks with L/I scoring, mitigation in place and
  residual actions; the register is appended to every phase report from now on.

## End-to-end closure demonstration (fresh, real, no mocks)

`scripts/run_phase2c_closure_demo.py` on PostgreSQL + token auth + independent
worker + AI planner (glm-4-plus) + real engines:

- 26.433 s video / 26.434 s audio, diff **0.011 s**, 902,322 bps, 3,478,545
  bytes; full decode rc 0.
- 4 scenes, 6 phrase captions, timing `whisperx-attention-words`.
- **All 23 quality gates green**; verdict PASS.
- Evidence: `evidence/phase2c_closure/` (final video, SRT, captions_scenes,
  validation report, ledger, refusals, negative control, screenshots).

## Tests

- Backend: **102 tests passed** (74 at closure + 23 O5 security tests + 5
  post-corpus gate/caption/pack tests). The suite needs the toolchain on `PATH`
  (the auto-editor adapter test resolves the venv binary there). Includes the
  real-pipeline workflow test with real transcription, Remotion renders,
  loudnorm and gates.
- Frontend: 1 suite passed (JobDetail against the reconstructed API client),
  typecheck clean, production build green.
- Regression anchors kept: the original defective video still fails its gate
  set; static card / A/V mismatch / missing captions / quiet mix / legacy
  metadata all have dedicated negative controls.

## Open items (ordered)

1. 5-domain regression corpus + per-domain negative controls (exit criterion).
2. Human review sign-off recorded in `review.reviewed_by` for one sample.
3. GPU capacity measurement; only then capacity/cost promises.
4. O5 against real providers: a real ClamAV daemon, a real S3 provider, a real
   identity provider, and a shared rate-limit store for multi-worker APIs.

## Addendum — exit criteria #2 and #3 closed (28 December 2026)

The five-domain regression corpus was executed after this report's first issue.
It is a real run (PostgreSQL, token auth, independent worker, WhisperX, Remotion,
23-gate validator); evidence in `evidence/corpus_regression/`.

- **Criterion #2** (a regression group of ≥5 segments from different domains and
  ≥2 languages, passing the matrix): **closed**. Five segments — water_cycle (ar),
  photosynthesis (en), solar_system (ar), rock_cycle (en), states_of_matter (ar) —
  each 23/23 gates, A/V diff ≤ 0.011 s, caption confidence 0.877–0.983, every
  scene window cue-timed. Per-domain negative controls: **5/5 caught**
  (`negatives.json`). Four new packs are data only; eight new scene visuals.
- **Criterion #3** (a cost ledger showing cost per minute and time on the current
  machine): **closed**. 136.234 s delivered for 784.16 s of workflow time,
  ≈ $0.0266 → 345 s and ≈ $0.0117 per delivered minute on 2 vCPU / no GPU
  (`cost_ledger.json`; seconds measured, only the USD rate is a documented
  reference rate).
- **Criterion #4** (a signed human review of at least one sample, recorded as an
  official gate): **still open**. It cannot be closed by a gate or by this
  report; `review.reviewed_by` remains null in every delivered artifact.

Two gates were corrected in place while building the corpus (count stays 23):
`arabic_captions` → `caption_language` and `arabic_font` → `caption_font`. The
corrected language gate caught a real defect in the first run — English captions
terminated with an Arabic comma — which `build_phrase_captions` now avoids.
O1 was re-measured on the five-pack set: 5/5 unplanned domains refused (422).

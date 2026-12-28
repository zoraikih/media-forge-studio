# MEDIA FORGE — Development Progress

## Regression Corpus — exit criteria #2 and #3 closed (28 December 2026)

**Status:** measured, not claimed. Five segments, five domains, two languages
(Arabic and English), one real run through PostgreSQL, token auth, an
independent worker, WhisperX, Remotion and the 23-gate validator. Evidence in
`evidence/corpus_regression/` (videos, SRTs, scene plans, validation reports,
cost ledger, refusals, per-domain negative controls).

- Domains/packs: water_cycle (ar), photosynthesis (en), solar_system (ar),
  rock_cycle (en), states_of_matter (ar). Four new packs are data only
  (`SCENE_PACKS`), each with cue words, caption language and quality profile;
  eight new Remotion scene visuals render them.
- Every segment **passed 23/23 gates**; durations 26.4–27.7 s, bitrates
  904 kb/s–1.73 Mb/s, A/V diff ≤ 0.011 s, caption confidence 0.877–0.983,
  every scene window cue-timed.
- **Per-domain negative controls: 5/5 caught** (audio stripped, A/V mismatch,
  captions removed, static card, wrong-language captions).
- Cost ledger (criterion #3): 136.234 s delivered for 784.16 s of workflow
  time, ≈ $0.0266 → **345 s and ≈ $0.0117 per delivered minute** on 2 vCPU/no GPU.
- Two gates were **corrected in place, not added** (count stays 23):
  `arabic_captions` → `caption_language`, `arabic_font` → `caption_font`.
  The corrected gate immediately caught a real defect: English captions were
  terminated with an Arabic comma (`build_phrase_captions` now follows the
  caption language). Evidence: `tests/test_quality_gates.py`,
  `tests/test_caption_av.py`.
- O1 re-measured on the five-pack set: **5/5 unplanned domains refused** (422).
- Still open: criterion #4, a signed human review of one sample; GPU capacity;
  O5 against real providers.

## Post-Review Closure (O1-O7) — complete, Phase 3 still gated

**Date:** 28 December 2026. **Status:** all seven review orders closed
(O5 closed after the first closure report was issued); conditional acceptance
maintained. The independent review accepted the Phase 2 correction as a
technical repair and rejected it as readiness evidence; see
`docs/CLOSURE_REPORT.md`, `docs/SECURITY_MINIMUM_O5.md`,
`docs/QUALITY_COVERAGE_MATRIX.md`, `docs/REPRODUCIBILITY.md`,
`docs/RISK_REGISTER.md` and `evidence/phase2c_closure/` + `evidence/phase2d_o5/`.

- O1: SCENE_PACKS catalog (data-only); unknown domains refused loudly
  (HTTP 422 domain_not_planned). 5/5 out-of-scope API requests refused.
- O2: word probabilities, phrase confidence + needs_review queue, domain
  lexicon; the demo ASR error (صحب→سحب) corrected and recorded.
- O3: EBU R128 loudness gate + loudnorm (delivered artifact I=-22.3 LUFS),
  render determinism probe (frames_equal=true), per-node runtime ledger
  (159.259 s, ≈ $0.0054). Gate set 19 → 23; delivered video passes all.
- O4: coverage matrix + measured negative controls (original defective video:
  6/23 gates fail; applicable subset 6/20). Exit criterion (5-domain corpus)
  remains open.
- O5: boot-time fail-closed minimum, rate limiting, upload malware scan with
  recorded outcome, signed expiring URLs (local HMAC + S3 SigV4) and OIDC/JWKS;
  23 tests in `evidence/phase2d_o5/o5_tests.txt`. Real providers still
  unverified (no clamd daemon, S3 emulator only, no real IdP, in-process
  rate-limit store).
- O6/O7: reproducibility scope + risk register published.
- Environment: the earlier rollback had destroyed uncommitted files
  (engines/base, storage, jobstate, routers, main, worker, conftest, frontend
  api/App/styles, venvs, node_modules, small ASR model). Everything was
  reconstructed from the surviving tests and re-provisioned; backend 102 tests
  (74 baseline + 23 O5 + 5 corpus), frontend vitest + typecheck + build green.

## Phase 2 Correction — Quality Recovery

**Date:** 27 December 2026
**Status:** corrected video delivered; stopped for independent review
**Scope:** targeted remediation of the Phase 2 demo; no Phase 3, no purchases,
no public deployment; architecture preserved.

### Root cause (see docs/CORRECTION_ROOT_CAUSE.md)

- Static card: no scene plan, composition rendered only a title plus one caption.
- One 23.4 s caption: WhisperX produced 1 segment; word timestamps were persisted
  but not used by Remotion.
- 2.997 s A/V gap: silent 3 s intro concatenated with undelayed narration audio
  and a 0.5 s composition tail.
- 125 kb/s video: default CRF on static content; no export profile.
- False success: no quality gates.

### Correction

- Planner: canonical four water-cycle scenes with Arabic labels and cues;
  caption/export/quality profiles; transcript and timed-scenes inputs.
- Remotion: phrase captions from small-model (beam 5) word timestamps; scene
  windows from ordered cue search; four animated SVG scenes; RTL labels and
  captions; no tail; CRF 18 medium.
- FFmpeg: narration delayed by intro, `apad`, 0.5 s A/V fade; CRF 18 medium
  High yuv420p; 19 quality gates with explicit failure.
- Validation node reads timed scenes and captions; report asset retained.
- Tests: 83 backend + 9 frontend pass; new quality-gate, caption timing, A/V and
  regression tests; original defective video fails five gates.

### Production evidence

- AI planner (glm-4-plus), four scenes, 6 captions, all nodes completed.
- Final video: 26.433 s video / 26.432 s audio, diff 0.001 s; H.264 High
  1920x1080 30 fps yuv420p, 902,802 bps video; AAC 141,480 bps; 3,481,309 bytes.
- Decode rc 0; SSIM vs pre-concat sources 0.999911 (intro) / 0.997212 (narration).
- Scene windows: 0–12.72 s evaporation, 12.72–18.6 condensation,
  18.6–20.7 precipitation, 20.7–23.424 collection.
- Screenshots: login, Command Center, plan review, completed desktop/tablet,
  tall preview.
- Original video and evidence preserved unchanged in
  `evidence/phase2_correction/original/`.

### Known limitations

- Arabic wav2vec2 forced alignment unavailable offline; attention word timing is
  used (integrity verified, accuracy not benchmarked); one residual ASR error
  remains in the demo captions (human review required).
- Cue-based scene boundaries are approximate; precipitation lasts 2.1 s because
  the narration combines rain and return in one sentence.
- Artistic quality, pronunciation and semantic caption accuracy require human
  review; automated gates do not judge them.
- S3 storage unverified; GPU rendering unmeasured; rate limiting, OIDC, malware
  scanning and signed URLs remain pending.
- Environment note: the sandbox was restored mid-task; the working tree was
  restored before the correction and the full suite passes.

### Next step

Stop for independent review. Phase 3 remains blocked pending approval.

## Phase 2 — Execution Engine and First Complete Workflow (complete)

Phase 2 delivered the independent worker, DB queue, workflow orchestrator, AI
planner, single-user auth, PostgreSQL metadata, storage abstraction, adapters and
the first complete workflow. See `docs/ARCHITECTURE.md`, `docs/SECURITY.md`,
`docs/PERFORMANCE.md`, `docs/COSTS.md` and the Phase 2 review report.

## Phase 1 — Foundation (complete)

FastAPI control plane, React studio, migrations, upload validation, job
lifecycle, FFmpeg adapter, Skills Registry and decision record.

## Phase 0 — Discovery (complete)

Engine feasibility validated (FFmpeg, Remotion, Manim, Three.js; ASR model
provisioning closed in later phases). See the Phase 0 report.

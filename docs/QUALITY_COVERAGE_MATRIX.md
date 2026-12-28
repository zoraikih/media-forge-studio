# QUALITY COVERAGE MATRIX — post-review (O4)

Status: active · Owner: MEDIA FORGE team · Date: 28 December 2026
Governance rule (from the independent review): **a gate is added only if it
closes an empty cell of this matrix or replaces two existing gates.** Gate
count is not a success metric; coverage is.

## Quadrants

1. **T — Technical**: decodes, streams, codecs, container correctness.
2. **P — Perceptual**: looks/sounds right; loudness, motion, caption rendering.
3. **S — Semantic**: content matches intent; language, captions, human review.
4. **E — Economic**: cost, latency, reproducibility of the pipeline itself.

## Gate set (23 gates, post O1–O3)

| # | Gate | Quadrant | Enforced on | Negative control (known-bad sample) | Result |
|---|------|----------|-------------|--------------------------------------|--------|
| 1 | video_stream | T | all artifacts | original defective video | present, passes |
| 2 | audio_stream | T | all artifacts | video with stripped audio | not yet in corpus |
| 3 | video_codec | T | profile | wrong codec encode | not yet in corpus |
| 4 | audio_codec | T | profile | wrong codec encode | not yet in corpus |
| 5 | resolution | T | profile | 640x360 encode | not yet in corpus |
| 6 | fps | T | profile | 24 fps encode | not yet in corpus |
| 7 | pix_fmt | T | profile | yuv444 encode | not yet in corpus |
| 8 | video_bitrate | T+P | profile | original (125 kb/s) | **fails** |
| 9 | full_decode | T | all artifacts | truncated/corrupt file | not yet in corpus |
| 10 | av_duration_alignment | T | profile | original (2.997 s gap) | **fails** |
| 11 | caption_count | S | profile | original (1 cue) | **fails** |
| 12 | caption_timing | S | profile | shifted captions | not yet in corpus |
| 13 | caption_language | S | profile | empty captions / wrong-language captions | **fails** (missing-captions and wrong-language controls) |
| 14 | caption_confidence_recorded | S | corrected renders | legacy artifact without review metadata | **fails** (legacy-metadata control) |
| 15 | render_time_recorded | E | corrected renders | legacy artifact | **fails** (legacy-metadata control) |
| 16 | render_determinism | T+P | corrected renders | non-deterministic render (forced) | mechanism proven; corpus pending |
| 17 | required_scenes | S | pack profile | original (no scenes) | **fails** |
| 18 | scene_timing | S | pack profile | original (no scenes) | **fails** |
| 19 | frame_variation | P | profile | static card (synthetic) | **fails** |
| 20 | caption_rendering | P | profile | blank caption area | not yet in corpus |
| 21 | caption_font | T | all artifacts | host without a font for the declared script | environment-dependent |
| 22 | loudness_ebu_r128 | P | profile | -30 dB quiet mix (measured I=-21.8 LUFS vs -23±3) | **fails** on out-of-window mixes |
| 23 | artifact_integrity | T | all artifacts | zero-byte file | trivially covered |

## Corrections (renamed, not added — gate count stays 23)

Two gates were written against the Arabic demo and could not express a
bilingual product. They were **corrected in place**, so the governance rule
(new gate only if it closes an empty cell or replaces two) is not violated:

| Old gate | New gate | Why |
|---|---|---|
| `arabic_captions` (asserted "Arabic characters present" unconditionally) | `caption_language` | the quality profile now declares the caption language (`caption_language`, default `ar`); an `en` artifact must carry Latin captions and no Arabic script |
| `arabic_font` (checked DejaVu Sans only) | `caption_font` | checks that a font covering the declared script is actually installed (`Noto Naskh/Sans Arabic`, else DejaVu Sans; DejaVu Sans for Latin) |

Evidence: `tests/test_quality_gates.py::test_quality_gate_caption_language_is_declared_by_the_profile`
(Arabic captions satisfy `ar`, fail `en`; Latin captions satisfy `en`, fail `ar`)
and `::test_quality_gate_caption_font_follows_the_language`.

## Regression corpus (exit criterion #2, 28 December 2026)

Five segments, five domains, two languages, one real run (`scripts/run_corpus_regression.py`,
evidence in `evidence/corpus_regression/`). Every segment passed all 23 gates.

| Domain | Pack | Lang | Duration | Bitrate | Captions (min conf.) | Scenes (timing) | Workflow s | Gates |
|---|---|---|---|---|---|---|---|---|
| water_cycle | water_cycle v1.1.0 | ar | 26.433 s | 904,052 bps | 6 (0.877) | 4 (cue) | 167.657 | 23/23 |
| photosynthesis | photosynthesis v1.0.0 | en | 27.500 s | 1,366,348 bps | 7 (0.983) | 2 (cue) | 137.664 | 23/23 |
| solar_system | solar_system v1.0.0 | ar | 27.567 s | 1,148,267 bps | 7 (0.896) | 2 (cue) | 136.813 | 23/23 |
| rock_cycle | rock_cycle v1.0.0 | en | 27.067 s | 1,216,283 bps | 8 (0.977) | 2 (cue) | 137.689 | 23/23 |
| states_of_matter | states_of_matter v1.0.0 | ar | 27.667 s | 1,725,143 bps | 7 (0.907) | 2 (cue) | 204.337 | 23/23 |

Totals: 136.234 s delivered, 784.16 s of workflow time, ≈ $0.0266 → **345 s and
≈ $0.0117 per delivered minute** on the current machine (2 vCPU, no GPU).
`evidence/corpus_regression/cost_ledger.json`.

### Per-domain negative controls (each derived from that domain's own artifact)

| Domain | Injected defect | Gates that failed (of 23) |
|---|---|---|
| water_cycle | audio track stripped | 4: `audio_stream`, `audio_codec`, `av_duration_alignment`, `scene_timing` |
| solar_system | audio shortened to 5 s (A/V mismatch) | 3: `av_duration_alignment`, `scene_timing`, `loudness_ebu_r128` |
| photosynthesis | caption track emptied | 4: `caption_count`, `caption_timing`, `caption_language`, `caption_rendering` |
| rock_cycle | video replaced by a static card | 2: `video_bitrate`, `frame_variation` |
| states_of_matter | caption track swapped to English (wrong language) | 1: `caption_language` |

**5/5 negative controls caught**; no control passed the gate set. The wrong-language
control is the one that proves the corrected `caption_language` gate: before the
correction this defect was invisible, and it also exposed a real defect — English
captions were terminated with an Arabic comma, which the corrected gate caught in
the first run (`build_phrase_captions` now follows the caption language).

O1 re-measured on the new five-pack set: **5/5 unplanned domains refused** with
HTTP 422 `domain_not_planned` (`evidence/corpus_regression/o1_refusals.json`).

## Measured sensitivity (O4 negative controls)

- Original defective demo (125 kb/s, 2.997 s A/V gap, no scenes, 1 caption):
  **6 of 23 gates fail** (`video_bitrate`, `av_duration_alignment`, `caption_count`,
  `required_scenes`, `scene_timing`, `frame_variation`). Measured evidence:
  `evidence/phase2c_closure/negative_control_original.json`.
- 3 of the 23 gates do not apply to legacy artifacts (no render metadata) and
  1 is environment-dependent; on the applicable subset the known-bad sample
  trips 6 of 19 applicable gates (~32%).
- Synthetic static card: fails `frame_variation` (proven in tests).
- Synthetic A/V mismatch: fails `av_duration_alignment` (proven in tests).
- Missing captions: fail `caption_count` + `caption_language` (proven in tests).
- Wrong-language captions (Arabic cues on an `en` profile and vice versa): fail `caption_language` (proven in tests).
- Quiet mix: fails `loudness_ebu_r128` (proven in tests).
- Legacy artifact without review metadata: fails the three render-metadata gates
  (proven in tests).

**Honest reading (carried over from the review, updated 28 December 2026):** the
five-domain corpus with per-domain negative controls is now **executed and
measured** (above), so exit criterion #2 is closed and the corpus is no longer
an open promise. What it does not change: the set is still closer to a defect
mirror than to a coverage matrix, the semantic quadrant remains the thinnest
(six semantic checks, none of them judge meaning), and the economic quadrant has
one gate plus a ledger. The matrix remains the instrument that prevents gate
sprawl, not a claim of completeness. Human review of one signed sample is still
open (exit criterion #4) and cannot be closed by a gate.

## Deliberately NOT automated (human gates)

- Artistic quality, pronunciation, semantic caption accuracy (review verdict).
- Scene-boundary plausibility (cue-based windows are approximate).
- Subtitle review queue disposition (`captions_scenes.json → review`):
  a human must record `reviewed_by` before an artifact may be published.

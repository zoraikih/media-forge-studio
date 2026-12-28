# MEDIA FORGE — Automated Quality Gates (Phase 2 Correction)

A workflow is no longer considered successful merely because rendering completed.
The `validate` node runs the gates below and writes `validation.json`. If any
gate fails, the job ends `failed` with `error_code=validation_failed`, the
workflow ends `failed` (explicit, not a false success), and the report asset is
still registered for inspection. Human review remains mandatory for artistic
quality, Arabic pronunciation and semantic accuracy; automated gates do not claim
to judge those properties.

| # | Gate | Criterion | Failure evidence |
|---|------|-----------|-----------------|
| 1 | video_stream | H.264 video stream present | missing stream |
| 2 | audio_stream | AAC audio stream present | missing stream |
| 3 | video_codec | h264 | codec mismatch |
| 4 | audio_codec | aac | codec mismatch |
| 5 | resolution | 1920x1080 | wrong size |
| 6 | fps | 30/1 | wrong fps |
| 7 | pix_fmt | yuv420p | incompatible pixel format |
| 8 | video_bitrate | >= 500,000 bps sanity floor | original defective 125 kb/s fails |
| 9 | full_decode | ffmpeg decode rc 0, no error lines | decode failure |
| 10 | av_duration_alignment | video/audio within 0.15 s; no video-only tail | original 2.997 s gap fails |
| 11 | caption_count | >= 6 phrase cues | original 1 cue fails |
| 12 | caption_timing | monotonic, inside duration | out-of-order or out-of-range cues |
| 13 | arabic_captions | Arabic characters present | missing Arabic text |
| 14 | required_scenes | evaporation, condensation, precipitation, collection | missing stage |
| 15 | scene_timing | scene windows inside narration, coverage >= 85% | no scenes / bad coverage |
| 16 | frame_variation | max mean abs diff between sampled frames >= 2.0 | static card fails (original 0.39) |
| 17 | caption_rendering | caption-area stddev >= 4.0 at a caption midpoint | caption not rendered |
| 18 | arabic_font | DejaVu Sans available via fc-match | missing font |
| 19 | artifact_integrity | non-empty file, SHA-256 recorded | empty/corrupt file |

## Regression behaviour

The preserved original `final_video.mp4` was run through the same gates with its
original one-cue SRT: `valid=false`, failing `caption_count`,
`av_duration_alignment`, `video_bitrate`, `frame_variation` and `scene_timing`.
This is a required regression test (`tests/test_quality_gates.py`), so the
original defect cannot silently pass again.

## Human review required

- Visual composition quality, scene aesthetics, and whether a scene "reads" as
  the intended stage.
- Arabic pronunciation and dialect accuracy of the narration.
- Semantic correctness of ASR captions (the gate checks presence, timing and
  Arabic characters, not meaning).
- Choice of scenes for prompts that are not water-cycle videos.

## Post-review corrections (28 December 2026)

The authoritative gate list is `docs/QUALITY_COVERAGE_MATRIX.md` (23 gates, with
per-gate negative controls and the regression corpus results). Two gates listed
above were **corrected in place** when the product became bilingual, so the
count did not change: `arabic_captions` → `caption_language` (the profile
declares the caption language) and `arabic_font` → `caption_font` (checks the
font for the declared script). The corrected language gate immediately caught a
real defect: English captions were terminated with an Arabic comma.

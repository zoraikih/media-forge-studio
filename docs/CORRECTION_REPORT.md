# MEDIA FORGE — Phase 2 Correction Report (Quality Recovery)

**Mode:** controlled remediation of the Phase 2 production demo.
**Status:** corrected video delivered; stopped for independent review. Phase 3
remains blocked; no purchases; no public deployment.
**Original evidence preserved unchanged** in `evidence/phase2_correction/original/`.

## 1. Root cause analysis

Full analysis in `docs/CORRECTION_ROOT_CAUSE.md`, based on the original demo
PostgreSQL database, job parameters/results, final-file streams, frame motion
and a WhisperX replay:

| Defect | Evidence | Root cause |
|--------|----------|-------------|
| Prolonged static card | max consecutive frame diff 0.39 after the intro; `render_narrated` params only `title`, `language`, `srt`; `captions: 1` | The composition rendered only a title plus one caption; the plan requested no scenes or visual assets |
| One 23.4 s caption | WhisperX produced 1 segment / 35 words; only the SRT was passed to Remotion | No phrase segmentation; word timestamps were persisted but not used by the composition |
| Audio ended 2.997 s early | video 26.933 s vs audio 23.936 s | Silent 3 s intro concatenated with narration audio starting at t=0; composition also added a 0.5 s tail; no end-of-video policy |
| ~125 kb/s video | 125,219 bps; static title card | libx264 default CRF on nearly static content; no export profile; intro visually unrelated (solar system) |
| False success | validate checked ffprobe + decode only | No quality gates for scenes, captions, A/V, profile or visual variation |

## 2. Changed files and technical rationale

| File | Change | Rationale |
|------|--------|-----------|
| `backend/app/services/planner.py` | Canonical four water-cycle scenes with Arabic labels and narration cues; caption policy; export/quality profiles; transcript and captions-scenes inputs | Guarantee the four stages and phrase-level captions; keep AI planning and the operation allowlist |
| `backend/app/engines/remotion.py` | Parse transcript words; phrase captions (max 6 words / 3.4 s, Arabic punctuation); scene windows via ordered cue search; timed scenes JSON; render at `--crf=18 --x264-preset=medium` | Fix the static card and caption timing; explicit quality |
| `backend/app/engines/whisperx_job.py` | Fallback word timestamps use `beam_size=5`, `condition_on_previous_text=False` | Greedy decoding produced caption errors; small model WER 0.029 |
| `backend/app/engines/whisperx.py` | Allow the `small` model | Needed for accurate captions |
| `backend/app/engines/ffmpeg.py` | A/V policy: narration delayed by intro, `apad`, 0.5 s A/V fade; CRF 18 medium High yuv420p AAC 160k; 19 quality gates | Close the 3 s gap, intentional fade, export quality, no false success |
| `backend/app/services/workflows.py` | Collect timed captions/scenes JSON, phrase SRT and validation report | Deliverables reflect the corrected artifacts |
| `validation/remotion/src/NarrationVideo.tsx` | Four animated SVG scenes (evaporation, condensation, precipitation, collection), RTL labels and captions, crossfades, no 0.5 s tail | Visuals directly illustrate narration |
| `validation/remotion/src/WaterCycleIntro.tsx`, `Root.tsx` | Water-cycle Three.js intro; exact audio-length duration | Intro matches the topic; no tail |
| `backend/tests/test_{workflows,planner,adapters,caption_av,quality_gates}.py` | New assertions and regression tests | Reproduce the original failure and prevent recurrence |
| `scripts/run_phase2_demo.py` | Scene frames, caption/scene evidence, A/V, SSIM, validation, screenshots | Evidence for review |

## 3. Corrected workflow and quality gates

Workflow: prompt → AI planner (glm-4-plus) → plan validated → approval →
probe → extract_audio → WhisperX (small) → Three.js water-cycle intro →
Remotion narrated video with four scenes and phrase captions → FFmpeg concat
with audio delay/pad/fade → validate (19 gates) → deliverables.

Quality gates are documented in `docs/QUALITY_GATES.md`; failure produces an
explicit failed workflow with a retained report. Human review remains required
for artistic quality, pronunciation and semantic caption accuracy.

## 4. Test results

| Suite | Result |
|-------|--------|
| Backend pytest | **83 passed** (includes 4 quality-gate tests, 6 caption/A-V tests, workflow regression) |
| Frontend vitest | **9 passed** |
| Frontend build | passed |
| Original defective video through the new gates | FAILS (caption count, A/V, bitrate, frame variation, scene timing) |
| Corrected workflow through the gates | PASS |

Evidence: `evidence/phase2_correction/pytest_full.txt`, `vitest.txt`,
`frontend_build.txt`.

## 5. FFprobe report (new final video)

| Property | Value |
|----------|-------|
| Duration | 26.433 s (video), 26.432 s (audio), diff 0.001 s |
| Video | H.264 High, 1920x1080, 30 fps, yuv420p, 902,802 bps |
| Audio | AAC, 48 kHz stereo, 141,480 bps |
| Size | 3,481,309 bytes |
| Decode | rc 0, no problems |

Full metadata: `evidence/phase2_correction/demo/ffprobe_report.json`.

## 6. Full decode log

`evidence/phase2_correction/demo/decode.log` records the ffmpeg full decode of
the new final file: return code 0, no error lines.

## 7. Evidence frames from all four educational scenes

`evidence/phase2_correction/demo/frame_scene_*.png`:
evaporation (sun, sea, rising vapour, label التبخر), condensation (vapour
forming a cloud, التكاثف), precipitation (cloud and falling rain, التساقط),
collection (river returning to the sea with flow arrows, التجميع). Each frame
carries an Arabic caption with safe margins. Also `frame_caption.png` and
`frame_intro.png`.

## 8. Caption timing evidence

- 6 phrase captions from WhisperX small-model word timestamps (beam 5),
  `timing_method: whisperx-attention-words`; `phrase_captions.srt` and
  `captions_scenes.json`.
- Scene windows: evaporation 0.000–12.720 s, condensation 12.720–18.600 s,
  precipitation 18.600–20.700 s, collection 20.700–23.424 s (cue method).
- Captions appear and disappear with speech timing; Arabic punctuation is added
  per phrase. One residual ASR error ("صحب" for "سحب") remains in the demo
  captions; ASR small-model WER was 0.029. Word-level forced alignment is not
  claimed; wav2vec2 Arabic alignment was unavailable offline.

## 9. Audio/video synchronization results

- Narration is delayed by the 3 s intro (`adelay=3000`), padded to the video
  length, and both streams fade out over the final 0.5 s.
- Video 26.433 s, audio 26.432 s, diff 0.001 s; no video-only tail, no audio
  truncation, no accidental silent ending.
- SSIM against the pre-concat sources at full resolution: intro 0.999911,
  narration 0.997212; export CRF 18 medium preserves the source.

## 10. New final MP4

`evidence/phase2_correction/demo/final_video.mp4` (26.433 s, 3.48 MB,
H.264 High/AAC). The original `evidence/phase2_correction/original/final_video.mp4`
is preserved unchanged for comparison.

## 11. Known limitations

- Arabic wav2vec2 forced alignment is unavailable offline; word timing uses
  attention alignment (integrity checked, accuracy not benchmarked).
- Residual ASR errors remain possible (one visible in the demo); human review
  is required for caption semantics and pronunciation.
- Scene boundaries are cue-based and approximate; precipitation is 2.1 s of a
  23.4 s narration because the source sentence combines rain and return.
- Artistic quality is human-reviewed, not automated.
- S3 storage remains unverified; GPU rendering unmeasured; rate limiting, OIDC,
  malware scanning and signed URLs remain pending.
- Environment note: the sandbox was restored mid-task and removed some working
  files; the exact working tree was restored before the correction and the full
  suite passes (83 + 9). No functionality was changed by the restoration.

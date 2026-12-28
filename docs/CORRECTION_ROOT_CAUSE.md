# MEDIA FORGE — Phase 2 Correction: Root Cause Analysis

**Scope:** controlled remediation of the Phase 2 production demo, not a new phase.
**Method:** read-only inspection of the original PostgreSQL demo database, the
original `final_video.mp4`, job parameters/results, the composition and planner
source, and a replay of the WhisperX job on the same Arabic narration. No
production code was modified before this report. Phase 3 remains blocked.

## 1. Data flow traced

```
Prompt + narration asset
  → AI planner (glm-4-plus): narrated_video plan, 7 nodes, no scene data
  → approved → executed
  → probe → extract_audio → transcribe (WhisperX) → render_intro (solar scene)
  → render_narrated (Remotion) → concat (FFmpeg) → validate (ffprobe+decode)
  → final_video.mp4
```

## 2. What the planner requested

The workflow plan contained exactly these nodes:
`probe`, `extract_audio`, `transcribe`, `render_intro`, `render_narrated`,
`concat`, `validate`.

- **Scene descriptions / visual assets requested:** none. `plan.scenes` was
  absent; the planner had no scene concept.
- **render_narrated received:** `{title: "The Water Cycle", language: "ar",
  asset_id: <audio>, extra_inputs: {srt: <asset>}}`. No scene list, no caption
  segmentation policy, no export profile.
- **transcribe produced:** one 23.424 s segment, 35 word timestamps, aligner
  `faster-whisper-attention` (Arabic wav2vec2 model unavailable from
  huggingface.co; error recorded).
- **render_narrated result:** `captions: 1`, duration 23.424 s.

## 3. Root causes

### RCA-1 — Prolonged static card (visual defect)
The `NarrationVideo` composition renders only a title and the caption found by
`segments.find()`. With one 23.4 s segment, that caption covers the whole
narration, and the composition has no scene or visual variation. Frame motion
measured on the original: maximum consecutive mean absolute difference after
the intro was **0.39** (essentially static). The plan requested no scenes and
the adapter passed no scenes or word timestamps.

### RCA-2 — Captions not phrase-level
WhisperX (base, Arabic) returned **1 segment / 35 words**. The word timestamps
were persisted in the transcript JSON, but the workflow passed only the SRT to
Remotion; the composition consumed segment-level captions. Result: one caption
for the entire narration. Arabic forced alignment was unavailable, so the
verified method is attention-based word timing (integrity checked, accuracy not
benchmarked).

### RCA-3 — Audio ends 2.997 s before video
Final file: video 26.933 s, audio 23.936 s. The concat node appended a silent
3 s Three.js intro (SolarSystemScene) and mapped the narration audio starting at
t=0. The narration therefore played under the intro and ended 2.997 s before the
video. Two contributing details: the intro has no audio stream, and the
composition added a 0.5 s tail (`ceil((duration + 0.5) * fps)`), widening the
gap. There was no end-of-video policy.

### RCA-4 — ~125 kb/s video bitrate
The final concat re-encoded with libx264 at the default CRF (23) on a nearly
static card. x264 compresses static content extremely well; 125 kb/s is a
symptom of the static visuals, not proof of poor encoding quality. The intro was
also visually unrelated to the water cycle (solar system), and no export profile
was specified.

### RCA-5 — No quality gate
The validate node checked ffprobe metadata and a full decode only. It did not
check scene coverage, scene-to-narration mapping, caption presence/timing,
Arabic text rendering, A/V duration consistency, export profile, or scene visual
variation. The workflow therefore completed despite RCA-1–RCA-4.

## 4. Correction plan (smallest effective change)

1. Planner: add validated scenes with Arabic labels and narration cues, a
   phrase-caption policy and an export/quality profile; keep AI planning and the
   allowlist. Canonical water-cycle scenes guarantee the four stages.
2. Remotion adapter/composition: phrase captions from WhisperX word timestamps,
   scene windows from cue words, four animated SVG scenes (evaporation,
   condensation, precipitation, collection), Arabic RTL labels/captions, no
   0.5 s tail, scene crossfades.
3. Audio policy: narration delayed by the intro duration, audio padded/trimmed to
   the video length, intentional 0.5 s A/V fade-out; concat re-encoded at
   CRF 18 / preset medium / H.264 High / yuv420p, quality evaluated at full
   resolution before acceptance.
4. Quality gates in the validate node: scene coverage and required kinds,
   caption count/timing/Arabic presence, A/V duration tolerance, export profile
   (codec, resolution, fps, bitrate floor), full decode, frame variation and
   caption-area rendering. Failure is an explicit failed workflow with a report;
   human review remains mandatory for artistic quality and pronunciation.
5. Tests: caption timing, scene mapping, A/V alignment, export profile, quality
   gate, full decode, and a regression test that runs the gate on the original
   defective video and requires it to fail.

## 5. Evidence

- `evidence/phase2_correction/investigation/results.json` — original DB jobs,
  params, results, assets, workflow plan, final-file streams, frame motion,
  WhisperX replay.
- `evidence/phase2_correction/original/final_video.mp4` — unchanged original.
- Original demo screenshots and source snapshots preserved alongside it.

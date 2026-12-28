# MEDIA FORGE — Phase 2 Performance Measurements

Environment: Linux sandbox, 2 vCPU, 4.1 GiB RAM, CPU-only, SwiftShader WebGL
(`--gl=swangle`; ANGLE could not create a context on this host). Renders are
90 frames at 30 fps (3.0 s) unless stated. Peak RSS includes Node, the Remotion
bundler and Chrome Headless Shell.

## Three.js scenes (Remotion, 1920x1080)

| Scene | Resolution | Wall (s) | CPU (s) | Peak RSS (MB) | Output | Frames/s |
|-------|-----------|----------|---------|---------------|--------|----------|
| Torus knot | 1920x1080 | 24.06 | 10.62 | 937.8 | 586 KB | 3.74 |
| Solar system | 1920x1080 | 12.42 | 7.20 | 857.5 | 54 KB | 7.25 |
| PBR materials | 1920x1080 | 27.65 | 8.64 | 860.3 | 185 KB | 3.25 |
| Particles | 1920x1080 | 15.69 | 12.37 | 860.3 | 2,400 KB | 5.74 |
| Torus knot (scale 0.5) | 960x540 | 19.12 | 6.64 | 861.2 | 217 KB | 4.71 |

Observations: wall time is dominated by frame capture/encoding rather than CPU
time; peak RSS is roughly constant (~860–940 MB) because Chrome is the baseline
cost. Software WebGL is acceptable for short scenes; production 60 s videos on
CPU will take minutes per render and should run on a GPU-backed or larger worker
pool. The 960x540 render was only ~20% faster than 1080p because Chrome
overheads dominate short clips.

## Production workflow stages (PostgreSQL + worker, Arabic narration)

Demo run 1: probe 0.1 s, extract_audio 0.4 s, transcribe 13.6 s, render_intro
12.6 s, render_narrated 50.9 s, concat 7.2 s, validate 1.4 s.
Demo run 2: probe 0.1 s, extract_audio 0.4 s, transcribe 13.4 s, render_intro
13.3 s, render_narrated 52.4 s, concat 7.4 s, validate 1.4 s.

The 23.4 s Arabic narration rendered as a 1080p captioned video in ~51–52 s
(about 2.2x real time on software WebGL). WhisperX base transcription took
~13 s on CPU. End-to-end wall time (including planning and process startup) was
about 100 s for a 26.9 s deliverable.

## Guidance

- Budget ~2–3x video duration per 1080p Remotion render on this CPU class;
  measure on the target worker before committing render timeouts.
- Run Remotion workers with more cores or GPU; the narrated composition is the
  dominant cost, followed by WhisperX.
- Keep WhisperX on CPU with the base multilingual model for short clips; GPU
  nodes reduce transcribe time and enable larger models.
- Peak RSS of ~0.9 GB per render worker is the floor for capacity planning;
  add concurrency headroom and container memory limits.

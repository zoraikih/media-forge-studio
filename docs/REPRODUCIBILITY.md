# REPRODUCIBILITY SCOPE (O6)

Status: active · Date: 28 December 2026
Question the review demanded an answer to: **what is bit-exact, what is only
perceptually stable, and how do we know?**

## What IS bit-exact

| Component | Mechanism |
|-----------|-----------|
| Stored artifacts | Content-addressed storage: key = `assets/<sha256[0:2]>/<sha256><ext>`; identity is the sha256 of the bytes at rest (`LocalStorage.save_file`) |
| Plans | Canonical plans are JSON, version 2; same prompt + same pack → same node graph |
| Gate reports | `validation.json` embeds the sha256 prefix of the validated bytes |
| Upload validation | Deterministic magic-byte sniffing + extension allowlist |

## What is NOT bit-exact (measured, not assumed)

| Component | Reality | Evidence |
|-----------|---------|----------|
| MP4 container bytes | ffmpeg writes creation_time into `mvhd`; two identical encodes produce different container hashes | structural, not re-measured per run |
| Remotion video renders | Chromium render pipeline; deterministic for fixed props in practice but no bit-level guarantee | O3 determinism probe below |
| WhisperX / faster-whisper | CPU int8, beam 5 — deterministic for a fixed build in practice; no cross-version guarantee | not guaranteed |

## O3 determinism probe (implemented, runs on every narration render)

After every `render_narrated`, the adapter renders the same still frame twice
(`remotion still`, frame 90, identical props) and compares the PNG bytes:

```
determinism: {checked: true, frames_equal: true, frame: 90,
              sha256_1: "60c7e88511addf13", sha256_2: "60c7e88511addf13"}
```

- Identical bytes → gate `render_determinism` passes.
- A mismatch is recorded (`frames_equal: false`) and the gate fails; it is
  never silenced.
- Scope: this proves frame-level determinism of the composition + props, not
  bit-exactness of the whole video encode. Full-video double-render is
  deliberately NOT run per workflow (doubles cost); it remains a manual
  verification step (see COSTS.md).

## Cost of verification (measured, not estimated)

- Determinism probe: 2 still renders ≈ 8-12 s per workflow (inside the 78 s
  `render_narrated` budget).
- Loudness measurement (ebur128): ~1-2 s per validated artifact.
- Per-node wall-clock ledger: zero extra cost (timestamps only).
- Full workflow measured on 28 Dec 2026: 159.259 s total compute
  (probe 0.07 + extract_audio 0.57 + transcribe 17.41 + render_intro 31.71 +
  render_narrated 78.28 + concat 25.95 + validate 5.27),
  annotated as ≈ $0.0054 at the reference-host rate ($0.122/CPU-hour).
  Source: `evidence/phase2c_closure/closure_results.json → orders.O3_ledger`.

## What would make renders fully bit-exact (Phase 3 candidates)

1. Pin the Chromium build + disable all thread-pool nondeterminism (already
   `--concurrency=2`; frame-level equal today).
2. Normalize container metadata (`-fflags +bitexact -flags:v +bitexact`) and
   compare stream hashes (`-map 0:v -c copy -f md5`) instead of file hashes.
3. Cross-version lockfile for ffmpeg/x264 (already fixed builds in this
   sandbox; not portable yet).

# Three.js scene performance (Phase 2)

| Scene | Resolution | Wall (s) | CPU (s) | Peak RSS (MB) | Output | Frames/s |
|-------|-----------|----------|---------|---------------|--------|----------|
| ThreeValidation | 1920x1080 | 24.06 | 10.62 | 937.8 | 586 KB | 3.74 |
| SolarSystemScene | 1920x1080 | 12.42 | 7.2 | 857.5 | 54 KB | 7.25 |
| MaterialScene | 1920x1080 | 27.65 | 8.64 | 860.3 | 185 KB | 3.25 |
| ParticlesScene | 1920x1080 | 15.69 | 12.37 | 860.3 | 2400 KB | 5.74 |
| ThreeValidation | 960x540 | 19.12 | 6.64 | 861.2 | 217 KB | 4.71 |

All five renders succeeded; frames extracted and checked non-blank.
Peak RSS range: 857.5–937.8 MB.
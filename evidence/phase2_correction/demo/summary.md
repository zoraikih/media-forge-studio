# Phase 2 corrected production demonstration

- database: PostgreSQL, API + independent worker, single-user auth
- workflow: ai / glm-4-plus -> completed
- scenes: 4 (evaporation, condensation, precipitation, collection)
- captions: 6 phrases (whisperx-attention-words)
- nodes: probe:completed, extract_audio:completed, transcribe:completed, render_intro:completed, render_narrated:completed, concat:completed, validate:completed
- stages: probe=0.1s, extract_audio=0.5s, transcribe=21.8s, render_intro=20.0s, render_narrated=63.3s, concat=23.4s, validate=3.7s
- A/V: video 26.433s, audio 26.432s, diff 0.001s
- bitrate: video 902802 bps, audio 141480 bps
- decode rc=0, problems=none
- SSIM vs source: {'intro': {'ssim': 0.999911, 'returncode': 0}, 'narration': {'ssim': 0.997212, 'returncode': 0}}
- screenshots: 6
- verdict: PASS
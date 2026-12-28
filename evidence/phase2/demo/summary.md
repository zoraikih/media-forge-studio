# Phase 2 production demonstration

- database: PostgreSQL, API + independent worker, single-user auth
- workflow: ai / glm-4-plus -> completed
- nodes: probe:completed, extract_audio:completed, transcribe:completed, render_intro:completed, render_narrated:completed, concat:completed, validate:completed
- stages: probe=0.1s, extract_audio=0.4s, transcribe=13.4s, render_intro=13.3s, render_narrated=52.4s, concat=7.4s, validate=1.4s
- deliverable: 818023 bytes, 26.933333s, streams=2
- decode rc=0, problems=none
- screenshots: 5
- verdict: PASS
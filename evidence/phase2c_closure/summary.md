# Post-review closure demonstration (O1-O7)

- O1: 5/5 out-of-scope requests refused (domain_not_planned)
- O2: lexicon corrections=1, needs_review=0/6, asr_clean=True
- O3: loudness=I=-22.3 LUFS (target -23.0 ± 3.0), peak=-7.7 dBFS (max -1.0)
- O3: determinism frames_equal=True
- O3: ledger={'nodes': {'probe': 0.07, 'extract_audio': 0.571, 'transcribe': 17.411, 'render_intro': 31.706, 'render_narrated': 78.282, 'concat': 25.954, 'validate': 5.265}, 'total_seconds': 159.259, 'estimated_cost_usd': 0.0054}
- O4: original video fails 6/23 gates: ['video_bitrate', 'av_duration_alignment', 'caption_count', 'required_scenes', 'scene_timing', 'frame_variation']
- deliverable: 26.433s / 3478545 bytes, video 902322 bps, av_diff 0.011s
- stages: probe=0.07s, extract_audio=0.571s, transcribe=17.411s, render_intro=31.706s, render_narrated=78.282s, concat=25.954s, validate=5.265s
- gates: 23 total, failed=none
- verdict: PASS
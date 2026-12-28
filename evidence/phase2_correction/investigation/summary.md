# Original demo root-cause data (read-only)

- plan nodes: ['probe', 'extract_audio', 'transcribe', 'render_intro', 'render_narrated', 'concat', 'validate']
- plan has scenes: False
- render_narrated params: {"title": "The Water Cycle", "language": "ar", "asset_id": "b5c34cb548e44cc99b87b30076c4d87f", "extra_inputs": {"srt": "933a1b76f40044c0806c40de1ce1b882"}}
- render_narrated result: {"title": "The Water Cycle", "language": "ar", "duration_s": 23.424, "captions": 1, "audio": "63e7781dd4e19501ecd9ec16f25afc2fc54ec6ec604c24fc4b72772b0ce65754.m4a"}
- transcribe result: {"engine": "WhisperX", "model": "base", "language": "ar", "duration_s": 23.424, "segments": 1, "words": 35, "aligner": "faster-whisper-attention", "aligner_error": "ValueError: The chosen align_model \"jonatasgrosman/wav2vec2-large-xlsr-53-arabic\" could not be found in huggingface (https://huggingf
- WhisperX replay: 1 segments, 35 words, aligner=faster-whisper-attention
- final A/V mismatch: 2.997 s; video bitrate 125219 bps
- frame motion max diff after intro: 0.39
- composition has scenes: False; planner emits scenes: False
# Arabic ASR evaluation (Phase 2)

Ground truth: دورة الماء عملية طبيعية مستمرة تحدث في الطبيعة. تبدأ حين يتبخر الماء من البحار و...

| Model | Sample | Duration | CER | WER | Words | Timing OK |
|-------|--------|----------|-----|-----|-------|-----------|
| tiny | gtts_ar | 23.424s | 0.2051 | 0.6 | 34 | True |
| tiny | espeak_ar | 17.762s | 0.7692 | 1.0 | 25 | True |
| base | gtts_ar | 23.424s | 0.0577 | 0.2571 | 35 | True |
| base | espeak_ar | 17.762s | 0.7436 | 1.0 | 35 | True |

WhisperX transcribe: ok; CER 0.0449 / WER 0.1714

Arabic wav2vec2 alignment: unavailable (The chosen align_model "jonatasgrosman/wav2vec2-large-xlsr-53-arabic" could not be found in huggingface (https://huggingface.co/models) or torchaudio (https://pytorch.org/audio/stable/pipelines.html#i)

Best model by CER: base
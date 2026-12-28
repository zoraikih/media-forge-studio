#!/usr/bin/env bash
# Restore Phase 1/2 media fixtures lost in the sandbox rollback.
set -euo pipefail
cd /home/z/my-project/media-forge
mkdir -p validation/evidence
cd validation/evidence

echo "[1/6] sample 1080p video with audio"
ffmpeg -y -f lavfi -i testsrc2=size=1920x1080:rate=30 \
  -f lavfi -i sine=frequency=440:sample_rate=48000 -t 5 \
  -c:v libx264 -preset veryfast -pix_fmt yuv420p -c:a aac -b:a 128k sample_1080p_5s.mp4

echo "[2/6] extracted audio wav + mp3"
ffmpeg -y -i sample_1080p_5s.mp4 -vn -c:a pcm_s16le audio.wav
ffmpeg -y -i sample_1080p_5s.mp4 -vn -c:a libmp3lame -b:a 192k audio.mp3

echo "[3/6] Arabic narration samples"
python3 - <<'PY'
from pathlib import Path
text = ("دورة الماء عملية طبيعية مستمرة تحدث في الطبيعة. "
        "تبدأ حين يتبخر الماء من البحار والمحيطات بفعل حرارة الشمس. "
        "يتكثف بخار الماء في السماء على شكل سحب. "
        "ثم يسقط المطر على الأرض ويعود الماء إلى البحار.")
Path("arabic_text.txt").write_text(text)
try:
    from gtts import gTTS
    gTTS(text=text, lang="ar").save("arabic_narration.mp3")
    print("gTTS narration saved")
except Exception as exc:
    print("gTTS unavailable:", exc)
PY
if [ -f arabic_narration.mp3 ]; then
  ffmpeg -y -i arabic_narration.mp3 -ar 16000 -ac 1 arabic_narration_16k.wav
else
  espeak-ng -v ar -w arabic_narration_16k.wav -f arabic_text.txt
fi
espeak-ng -v ar -w arabic_espeak_16k.wav -f arabic_text.txt

echo "[4/6] auto-editor silence/tone input (12 s)"
ffmpeg -y -f lavfi -i anullsrc=r=48000:cl=mono -t 3 seg1.wav
ffmpeg -y -f lavfi -i sine=frequency=440:sample_rate=48000 -t 3 seg2.wav
ffmpeg -y -f lavfi -i anullsrc=r=48000:cl=mono -t 3 seg3.wav
ffmpeg -y -f lavfi -i sine=frequency=440:sample_rate=48000 -t 3 seg4.wav
ffmpeg -y -i seg1.wav -i seg2.wav -i seg3.wav -i seg4.wav \
  -filter_complex "[0:a][1:a][2:a][3:a]concat=n=4:v=0:a=1" audio_12s.wav
ffmpeg -y -f lavfi -i testsrc2=size=1280x720:rate=30 -i audio_12s.wav -t 12 \
  -c:v libx264 -preset veryfast -pix_fmt yuv420p -c:a aac -shortest auto_editor_input.mp4

echo "[5/6] flite speech sample"
ffmpeg -y -f lavfi -i "flite=text='This is a Media Forge speech recognition validation transcript.':voice=kal" \
  -ar 16000 -ac 1 speech_16k.wav

echo "[6/6] frame sample"
ffmpeg -y -ss 2 -i sample_1080p_5s.mp4 -frames:v 1 frame_2s.png
ls -la sample_1080p_5s.mp4 audio.wav arabic_narration_16k.wav auto_editor_input.mp4 speech_16k.wav

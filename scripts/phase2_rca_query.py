#!/usr/bin/env python3
"""Phase 2 correction - read-only root cause investigation on the original demo DB."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import psycopg
from PIL import Image, ImageChops, ImageStat

ROOT = Path("/home/z/my-project/media-forge")
EV = ROOT / "evidence" / "phase2_correction" / "investigation"
EV.mkdir(parents=True, exist_ok=True)
PGDATA = ROOT / "evidence" / "phase2" / "demo" / "pgdata"
VIDEO = ROOT / "evidence" / "phase2" / "demo" / "final_video.mp4"
AUDIO = ROOT / "validation" / "evidence" / "arabic_narration_16k.wav"

report: dict = {}

with psycopg.connect(host=str(PGDATA), port=5432, user="postgres", dbname="postgres") as conn, conn.cursor() as cur:
    cur.execute("select id, kind, state, params, result, error_code from jobs order by created_at")
    jobs = [{"id": r[0], "kind": r[1], "state": r[2], "params": r[3], "result": r[4], "error_code": r[5]}
            for r in cur.fetchall()]
    report["jobs"] = jobs
    cur.execute("select original_name, kind, role, status, size_bytes, metadata_json from assets order by created_at")
    report["assets"] = [{"name": r[0], "kind": r[1], "role": r[2], "status": r[3], "size": r[4],
                         "metadata_keys": sorted((r[5] or {}).keys())} for r in cur.fetchall()]
    cur.execute("select title, source, model, template, plan, nodes, state, result from workflows order by created_at")
    report["workflows"] = [{"title": r[0], "source": r[1], "model": r[2], "template": r[3],
                             "plan": r[4], "nodes": r[5], "state": r[6], "result": r[7]}
                            for r in cur.fetchall()]

probe = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(VIDEO)],
                       capture_output=True, text=True)
data = json.loads(probe.stdout) if probe.returncode == 0 else {}
video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
report["final_file"] = {
    "format_duration_s": float(data.get("format", {}).get("duration", 0)),
    "size_bytes": int(data.get("format", {}).get("size", 0)),
    "video": {"codec": video.get("codec_name"), "profile": video.get("profile"), "width": video.get("width"),
              "height": video.get("height"), "fps": video.get("r_frame_rate"),
              "duration_s": float(video.get("duration", 0)), "bitrate": int(video.get("bit_rate", 0))},
    "audio": {"codec": audio.get("codec_name"), "duration_s": float(audio.get("duration", 0)),
              "bitrate": int(audio.get("bit_rate", 0)), "channels": audio.get("channels")},
    "av_mismatch_s": round(float(video.get("duration", 0)) - float(audio.get("duration", 0)), 3),
}
decode = subprocess.run(["ffmpeg", "-v", "error", "-i", str(VIDEO), "-f", "null", "-"],
                        capture_output=True, text=True)
report["decode"] = {"returncode": decode.returncode,
                    "problems": [l for l in decode.stderr.splitlines() if "error" in l.lower()]}

frames_dir = EV / "frames"; frames_dir.mkdir(exist_ok=True)
images = []
for second in [4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26]:
    out = frames_dir / f"orig_{second}s.png"
    subprocess.run(["ffmpeg", "-y", "-ss", str(second), "-i", str(VIDEO), "-frames:v", "1", str(out)], capture_output=True)
    if out.exists():
        images.append((second, Image.open(out).convert("RGB").resize((160, 90))))
diffs = [{"from": a, "to": b, "mean_abs_diff": round(sum(ImageStat.Stat(ImageChops.difference(x, y)).mean) / 3, 3)}
         for (a, x), (b, y) in zip(images, images[1:])]
report["frame_motion"] = {"samples": [s for s, _ in images], "consecutive_diffs": diffs,
                          "max_diff": max((d["mean_abs_diff"] for d in diffs), default=0)}

# Reproduce the exact WhisperX job on the same narration to recover word timing.
work = EV / "whisperx_replay"; work.mkdir(exist_ok=True)
wx = subprocess.run(["python3", "-m", "app.engines.whisperx_job", str(AUDIO), str(work),
                     str(ROOT / "models" / "faster-whisper-base"), "ar", "base"],
                    cwd=ROOT / "backend", capture_output=True, text=True, timeout=600)
payload = json.loads((work / "transcript.json").read_text()) if (work / "transcript.json").exists() else {}
report["whisperx_replay"] = {"returncode": wx.returncode, "stdout_tail": wx.stdout[-300:],
                             "language": payload.get("language"), "segments": len(payload.get("segments", [])),
                             "words": len(payload.get("words", [])), "aligner": payload.get("aligner"),
                             "aligner_error": payload.get("aligner_error"),
                             "first_words": payload.get("words", [])[:10],
                             "srt_bytes": (work / "transcript.srt").stat().st_size if (work / "transcript.srt").exists() else 0}

composition = (ROOT / "validation" / "remotion" / "src" / "NarrationVideo.tsx").read_text()
planner = (ROOT / "backend" / "app" / "services" / "planner.py").read_text()
remotion_adapter = (ROOT / "backend" / "app" / "engines" / "remotion.py").read_text()
report["source_analysis"] = {
    "composition_has_scenes": "scenes" in composition,
    "composition_visuals": "title + one caption (segments.find())",
    "planner_has_scenes": "scenes" in planner,
    "planner_render_params": "title, language only",
    "adapter_passes_scenes_or_words": ("scenes" in remotion_adapter) or ("words" in remotion_adapter),
}

render_job = next((j for j in jobs if j["kind"] == "render_narrated"), {})
transcribe = next((j for j in jobs if j["kind"] == "transcribe"), {})
report["dataflow"] = {
    "plan_nodes": [n["id"] for n in (report["workflows"][0]["plan"].get("nodes", []) if report["workflows"] else [])],
    "plan_has_scenes": bool(report["workflows"] and report["workflows"][0]["plan"].get("scenes")),
    "transcribe_result": transcribe.get("result"),
    "render_narrated_params": render_job.get("params"),
    "render_narrated_result": {k: v for k, v in (render_job.get("result") or {}).items() if k != "outputs"},
}
lines = ["# Original demo root-cause data (read-only)", "",
         f"- plan nodes: {report['dataflow']['plan_nodes']}",
         f"- plan has scenes: {report['dataflow']['plan_has_scenes']}",
         f"- render_narrated params: {json.dumps(report['dataflow']['render_narrated_params'])[:300]}",
         f"- render_narrated result: {json.dumps(report['dataflow']['render_narrated_result'])[:300]}",
         f"- transcribe result: {json.dumps(report['dataflow']['transcribe_result'])[:300]}",
         f"- WhisperX replay: {report['whisperx_replay']['segments']} segments, {report['whisperx_replay']['words']} words, aligner={report['whisperx_replay']['aligner']}",
         f"- final A/V mismatch: {report['final_file']['av_mismatch_s']} s; video bitrate {report['final_file']['video']['bitrate']} bps",
         f"- frame motion max diff after intro: {report['frame_motion']['max_diff']}",
         f"- composition has scenes: {report['source_analysis']['composition_has_scenes']}; planner emits scenes: {report['source_analysis']['planner_has_scenes']}"]
(EV / "results.json").write_text(json.dumps(report, indent=2, default=str))
(EV / "summary.md").write_text("\n".join(lines))
print("\n".join(lines))

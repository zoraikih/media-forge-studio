#!/usr/bin/env python3
"""MEDIA FORGE — post-review closure demonstration (O1-O7 evidence).

Same real vertical slice as the Phase 2 correction demo (PostgreSQL, token
auth, independent worker, AI planner, real engines), extended with the review
orders: scene-pack refusal (O1), caption lexicon + review queue (O2), EBU R128
loudness + determinism + cost ledger (O3), and negative-control sensitivity on
the original defective video (O4). No mocks.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import pgserver
from PIL import Image, ImageStat

ROOT = Path("/home/z/my-project/media-forge")
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
EV = ROOT / "evidence" / "phase2c_closure"
SHOTS = EV / "screenshots"
EV.mkdir(parents=True, exist_ok=True)
SHOTS.mkdir(parents=True, exist_ok=True)
CHROME = "/home/z/.cache/puppeteer/chrome-headless-shell/linux-158.0.8127.88/chrome-headless-shell-linux64/chrome-headless-shell"
TOKEN = "demo-token-phase2c"
ADMIN_USER = "demo-admin"
ADMIN_PASSWORD = "demo-password-phase2c"
API = "http://127.0.0.1:8000/api/v1"
UI = "http://127.0.0.1:5173"

sys.path.insert(0, str(BACKEND))

server = pgserver.get_server(EV / "pgdata")
uri = server.get_uri()
storage = Path(tempfile.mkdtemp(prefix="mediaforge-closure-"))

env = os.environ.copy()
env.update({
    "PATH": "/home/z/.venv/bin:" + os.environ.get("PATH", ""),
    "MEDIAFORGE_DATABASE_URL": uri,
    "MEDIAFORGE_ENV": "prod",
    "MEDIAFORGE_AUTH_MODE": "token",
    "MEDIAFORGE_AUTH_TOKEN": TOKEN,
    "MEDIAFORGE_ADMIN_USERNAME": ADMIN_USER,
    "MEDIAFORGE_ADMIN_PASSWORD": ADMIN_PASSWORD,
    "MEDIAFORGE_STORAGE_ROOT": str(storage),
    "MEDIAFORGE_MODELS_DIR": str(ROOT / "models"),
    "MEDIAFORGE_REMOTION_PROJECT_DIR": str(ROOT / "validation" / "remotion"),
    "MEDIAFORGE_MANIM_BIN": str(ROOT / "venvs" / "manim" / "bin" / "manim"),
    "MEDIAFORGE_MANIM_SCENE_FILE": str(ROOT / "validation" / "manim" / "scene.py"),
    "MEDIAFORGE_JOB_RUNNER_ENABLED": "false",
    "MEDIAFORGE_LOG_FORMAT": "text",
})

procs: list[subprocess.Popen] = []


def start(cmd, cwd, log_name, extra_env=None):
    handle = open(EV / log_name, "w")
    proc = subprocess.Popen(cmd, cwd=cwd, env={**env, **(extra_env or {})},
                            stdout=handle, stderr=subprocess.STDOUT)
    procs.append(proc)
    return proc


def main() -> int:
    # O4: negative-control sensitivity on the original defective video, measured
    # with the current (post-review) gate set before the demo starts.
    from app.engines.ffmpeg import FFmpegAdapter

    original_video = ROOT / "evidence" / "phase2_correction" / "original" / "final_video.mp4"
    original_srt = ROOT / "evidence" / "phase2_correction" / "original" / "final_transcript.srt"
    water_quality = {
        "captions_min": 6, "min_video_bitrate_bps": 500_000, "av_tolerance_seconds": 0.15,
        "required_scenes": ["evaporation", "condensation", "precipitation", "collection"],
        "width": 1920, "height": 1080, "fps": 30,
        "codecs": {"video": "h264", "audio": "aac"},
        "loudness_target_lufs": -23.0, "loudness_tolerance_lufs": 3.0,
        "true_peak_max_dbtp": -1.0,
    }
    adapter = FFmpegAdapter()
    (EV / "negative_control").mkdir(parents=True, exist_ok=True)
    negative = adapter.run("validate", {"quality": water_quality, "scenes": []},
                           original_video, EV / "negative_control", threading.Event(),
                           lambda _m: None,
                           extra_inputs={"captions": original_srt})
    failed_gates = [c["check"] for c in negative.metadata["checks"] if not c["ok"]]
    gate_total = len(negative.metadata["checks"])
    (EV / "negative_control_original.json").write_text(
        json.dumps(negative.metadata, indent=2, ensure_ascii=False))

    start([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
          BACKEND, "api.log")
    start([sys.executable, "-m", "app.worker"], BACKEND, "worker.log",
          {"MEDIAFORGE_WORKER_ID": "closure-worker-1"})
    start(["npm", "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173"], FRONTEND, "vite.log")

    client = httpx.Client(timeout=120)
    headers = {"X-API-Key": TOKEN}
    deadline = time.time() + 90
    while time.time() < deadline:
        try:
            if client.get(f"{API}/health").status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    else:
        raise RuntimeError("API did not become healthy")

    # O1 evidence: 5 out-of-scope requests -> 5 explicit refusals through the API.
    refusals = []
    project = client.post(f"{API}/projects", headers=headers,
                          json={"name": "Post-Review Closure Demo",
                                "description": "O1-O7 closure evidence"}).json()
    with open(ROOT / "validation" / "evidence" / "arabic_narration_16k.wav", "rb") as handle:
        upload = client.post(f"{API}/projects/{project['id']}/assets", headers=headers,
                             files={"file": ("water_cycle_narration.wav", handle, "audio/wav")})
    upload.raise_for_status()
    asset = upload.json()
    for prompt in ("Make an explainer about the solar system",
                   "فيديو عن الطبخ",
                   "A video about quantum computing",
                   "Football highlights reel",
                   "City timelapse montage"):
        response = client.post(f"{API}/projects/{project['id']}/workflows/plan", headers=headers,
                               json={"prompt": prompt, "asset_id": asset["id"], "use_ai": False})
        refusals.append({"prompt": prompt, "status": response.status_code,
                         "code": (response.json().get("error") or {}).get("code")})
    (EV / "o1_refusals.json").write_text(json.dumps(refusals, indent=2, ensure_ascii=False))

    prompt = ("Create a 30-second Arabic educational video about the water cycle "
              "with Arabic captions and a 3D intro.")
    planned = client.post(f"{API}/projects/{project['id']}/workflows/plan", headers=headers,
                          json={"prompt": prompt, "asset_id": asset["id"], "use_ai": True})
    planned.raise_for_status()
    workflow = planned.json()
    workflow_id = workflow["id"]

    def shot(name: str, size: str, url: str) -> dict:
        out = SHOTS / name
        profile = Path(tempfile.mkdtemp(prefix="mediaforge-chrome-"))
        subprocess.run([CHROME, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                        f"--user-data-dir={profile}",
                        f"--window-size={size}", "--virtual-time-budget=9000",
                        f"--screenshot={out}", url],
                       capture_output=True, timeout=120)
        shutil.rmtree(profile, ignore_errors=True)
        return {"file": name, "url": url, "bytes": out.stat().st_size if out.exists() else 0}

    shots = [
        shot("command_center_1280x900.png", "1280,900", f"{UI}/?token={TOKEN}#/command"),
        shot("workflow_proposed_1280x900.png", "1280,900",
             f"{UI}/?token={TOKEN}#/workflows/{workflow_id}"),
    ]

    approved = client.post(f"{API}/workflows/{workflow_id}/approve", headers=headers)
    approved.raise_for_status()
    executed = client.post(f"{API}/workflows/{workflow_id}/execute", headers=headers)
    executed.raise_for_status()

    deadline = time.time() + 900
    workflow_state = executed.json()
    while time.time() < deadline:
        workflow_state = client.get(f"{API}/workflows/{workflow_id}", headers=headers).json()
        if workflow_state["state"] in ("completed", "failed", "cancelled"):
            break
        time.sleep(2)
    if workflow_state["state"] != "completed":
        raise RuntimeError(f"workflow ended {workflow_state['state']}: {workflow_state.get('error_message')}")

    shots.append(shot("workflow_completed_1280x900.png", "1280,900",
                      f"{UI}/?token={TOKEN}#/workflows/{workflow_id}"))
    shots.append(shot("workflow_completed_tablet_768x1024.png", "768,1024",
                      f"{UI}/?token={TOKEN}#/workflows/{workflow_id}"))

    result = workflow_state["result"]
    video_id = result["video_asset_id"]
    download = client.get(f"{API}/assets/{video_id}/download", headers=headers)
    download.raise_for_status()
    video_path = EV / "final_video.mp4"
    video_path.write_bytes(download.content)

    probe = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                            "-show_format", "-show_streams", str(video_path)],
                           capture_output=True, text=True)
    metadata = json.loads(probe.stdout) if probe.returncode == 0 else {}
    decode = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video_path), "-f", "null", "-"],
                            capture_output=True, text=True)
    (EV / "decode.log").write_text(
        f"returncode={decode.returncode}\nstdout:\n{decode.stdout}\nstderr:\n{decode.stderr}\n")

    video_stream = next((s for s in metadata.get("streams", []) if s.get("codec_type") == "video"), {})
    audio_stream = next((s for s in metadata.get("streams", []) if s.get("codec_type") == "audio"), {})
    video_duration = float(video_stream.get("duration", 0) or 0)
    audio_duration = float(audio_stream.get("duration", 0) or 0)
    av_diff = round(video_duration - audio_duration, 3)

    captions_scenes = client.get(f"{API}/assets/{result['captions_scenes_asset_id']}/download",
                                 headers=headers).json()
    (EV / "captions_scenes.json").write_text(json.dumps(captions_scenes, indent=2, ensure_ascii=False))
    srt_text = client.get(f"{API}/assets/{result['srt_asset_id']}/download", headers=headers).text
    (EV / "phrase_captions.srt").write_text(srt_text)
    validation = client.get(f"{API}/assets/{result['validation_asset_id']}/download", headers=headers).json()
    (EV / "validation_report.json").write_text(json.dumps(validation, indent=2, ensure_ascii=False))
    if result.get("raw_transcript_asset_id"):
        raw = client.get(f"{API}/assets/{result['raw_transcript_asset_id']}/download", headers=headers).content
        (EV / "raw_transcript.json").write_bytes(raw)

    stages = {}
    for node_id, node in workflow_state["nodes"].items():
        if node.get("job_id"):
            job = client.get(f"{API}/jobs/{node['job_id']}", headers=headers).json()
            stages[node_id] = {
                "state": job["state"],
                "runtime_seconds": (job.get("result") or {}).get("runtime_seconds"),
                "error_code": job["error_code"],
            }

    scene_frames = {}
    concat_job = client.get(f"{API}/jobs/{workflow_state['nodes']['concat']['job_id']}", headers=headers).json()
    intro_s = float((concat_job.get("result") or {}).get("intro_s") or 0.0)
    for scene in captions_scenes["scenes"]:
        moment = intro_s + (float(scene["start"]) + float(scene["end"])) / 2
        out = EV / f"frame_scene_{scene['id']}.png"
        subprocess.run(["ffmpeg", "-y", "-ss", str(round(moment, 3)), "-i", str(video_path),
                        "-frames:v", "1", str(out)], capture_output=True)
        if out.exists():
            image = Image.open(out).convert("RGB").resize((160, 90))
            scene_frames[scene["id"]] = {"second": round(moment, 2), "kind": scene["kind"],
                                         "label": scene["label"],
                                         "stddev": [round(v, 1) for v in ImageStat.Stat(image).stddev]}
    first_caption = captions_scenes["captions"][0]
    cap_moment = intro_s + (first_caption["start"] + first_caption["end"]) / 2
    subprocess.run(["ffmpeg", "-y", "-ss", str(round(cap_moment, 3)), "-i", str(video_path),
                    "-frames:v", "1", str(EV / "frame_caption.png")], capture_output=True)

    report = {
        "environment": {"database": "PostgreSQL (pgserver)", "api": "uvicorn",
                        "worker": "python -m app.worker", "auth": "token + admin session",
                        "python": sys.version.split()[0], "node": "24.23.0"},
        "orders": {
            "O1_refusals": refusals,
            "O1_refused_count": sum(1 for r in refusals if r["code"] == "domain_not_planned"),
            "O2_lexicon_corrections": captions_scenes.get("lexicon_corrections", []),
            "O2_review": captions_scenes.get("review"),
            "O3_loudness_concat": (concat_job.get("result") or {}).get("loudness"),
            "O3_determinism": captions_scenes.get("determinism"),
            "O3_render_seconds": captions_scenes.get("render_seconds"),
            "O3_ledger": result.get("ledger"),
            "O4_negative_control": {"failed_gates": failed_gates, "failed_count": len(failed_gates),
                                    "gate_total": gate_total,
                                    "sample": original_video.name},
        },
        "workflow": {
            "id": workflow_id, "state": workflow_state["state"], "source": workflow_state["source"],
            "model": workflow_state["model"],
            "scene_pack": workflow_state["plan"].get("scene_pack"),
            "plan_scenes": [s["kind"] for s in workflow_state["plan"].get("scenes", [])],
        },
        "stages": stages,
        "captions": {"count": len(captions_scenes["captions"]),
                     "timing_method": captions_scenes["timing_method"],
                     "needs_review": sum(1 for c in captions_scenes["captions"] if c.get("needs_review")),
                     "confidences": [c.get("confidence") for c in captions_scenes["captions"]]},
        "scenes": [{"id": s["id"], "start": s["start"], "end": s["end"],
                    "timing_method": s["timing_method"]} for s in captions_scenes["scenes"]],
        "deliverable": {
            "video_bytes": video_path.stat().st_size,
            "video_duration_s": video_duration, "audio_duration_s": audio_duration,
            "av_diff_s": av_diff,
            "video_bitrate": int(video_stream.get("bit_rate", 0) or 0),
            "audio_bitrate": int(audio_stream.get("bit_rate", 0) or 0),
            "streams": [{"type": s.get("codec_type"), "codec": s.get("codec_name"),
                         "width": s.get("width"), "height": s.get("height"),
                         "bit_rate": s.get("bit_rate")} for s in metadata.get("streams", [])],
            "decode_returncode": decode.returncode,
            "validation_valid": validation.get("valid"),
            "failed_gates": [c["check"] for c in validation.get("checks", []) if not c["ok"]],
            "gate_total": len(validation.get("checks", [])),
            "loudness": next((c["detail"] for c in validation.get("checks", [])
                              if c["check"] == "loudness_ebu_r128"), None),
        },
        "scene_frames": scene_frames,
        "screenshots": shots,
    }
    asr_clean = "صحب" not in srt_text and "سحب" in srt_text
    report["verdict"] = bool(
        workflow_state["state"] == "completed"
        and validation.get("valid") is True
        and decode.returncode == 0
        and abs(av_diff) <= 0.15
        and report["orders"]["O1_refused_count"] == 5
        and len(captions_scenes["scenes"]) == 4
        and len(captions_scenes["captions"]) >= 6
        and (captions_scenes.get("determinism") or {}).get("frames_equal") is True
        and isinstance(captions_scenes.get("render_seconds"), (int, float))
        and (result.get("ledger") or {}).get("total_seconds", 0) > 0
        and asr_clean
    )
    report["asr_lexicon_clean"] = asr_clean
    (EV / "closure_results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))

    lines = ["# Post-review closure demonstration (O1-O7)", "",
             f"- O1: {report['orders']['O1_refused_count']}/5 out-of-scope requests refused (domain_not_planned)",
             f"- O2: lexicon corrections={len(captions_scenes.get('lexicon_corrections', []))}, "
             f"needs_review={report['captions']['needs_review']}/{report['captions']['count']}, asr_clean={asr_clean}",
             f"- O3: loudness={report['deliverable']['loudness']}",
             f"- O3: determinism frames_equal={(captions_scenes.get('determinism') or {}).get('frames_equal')}",
             f"- O3: ledger={report['orders']['O3_ledger']}",
             f"- O4: original video fails {len(failed_gates)}/{gate_total} gates: {failed_gates}",
             f"- deliverable: {video_duration:.3f}s / {video_path.stat().st_size} bytes, "
             f"video {report['deliverable']['video_bitrate']} bps, av_diff {av_diff}s",
             f"- stages: {', '.join(f'{k}={v['runtime_seconds']}s' for k, v in stages.items() if v['runtime_seconds'])}",
             f"- gates: {report['deliverable']['gate_total']} total, failed={report['deliverable']['failed_gates'] or 'none'}",
             f"- verdict: {'PASS' if report['verdict'] else 'FAIL'}"]
    (EV / "summary.md").write_text("\n".join(lines))
    print("\n".join(lines))
    return 0 if report["verdict"] else 1


if __name__ == "__main__":
    try:
        code = main()
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                proc.kill()
    sys.exit(code)

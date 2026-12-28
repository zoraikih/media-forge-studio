#!/usr/bin/env python3
"""MEDIA FORGE - Phase 2 production demonstration.

Real vertical slice on PostgreSQL with the separate execution-engine worker:
natural-language request -> AI-planned workflow -> approval -> worker execution
(FFmpeg, WhisperX, Remotion, Three.js intro) -> validated downloadable video.
Screenshots are captured from the running studio. No mocks.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pgserver
from PIL import Image, ImageStat

ROOT = Path("/home/z/my-project/media-forge")
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
EV = ROOT / "evidence" / "phase2_correction" / "demo"
SHOTS = EV / "screenshots"
EV.mkdir(parents=True, exist_ok=True)
SHOTS.mkdir(parents=True, exist_ok=True)
CHROME = "/home/z/.cache/puppeteer/chrome-headless-shell/linux-158.0.8127.88/chrome-headless-shell-linux64/chrome-headless-shell"
TOKEN = "demo-token-phase2"
ADMIN_USER = "demo-admin"
ADMIN_PASSWORD = "demo-password-phase2"
API = "http://127.0.0.1:8000/api/v1"
UI = "http://127.0.0.1:5173"

server = pgserver.get_server(EV / "pgdata")
uri = server.get_uri()
storage = Path(tempfile.mkdtemp(prefix="mediaforge-demo-"))

env = os.environ.copy()
env.update({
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


try:
    # 1. Apply migrations to the demo PostgreSQL database (production posture).
    migrate = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                             cwd=BACKEND, env=env, capture_output=True, text=True, timeout=180)
    if migrate.returncode != 0:
        raise RuntimeError(f"migration failed: {migrate.stderr[-400:]}")

    # 2. Start API, worker and studio.
    start([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
          BACKEND, "api.log")
    start([sys.executable, "-m", "app.worker"], BACKEND, "worker.log",
          {"MEDIAFORGE_WORKER_ID": "demo-worker-1"})
    start(["npm", "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173"], FRONTEND, "vite.log")

    client = httpx.Client(timeout=120)
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            if client.get(f"{API}/health").status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    else:
        raise RuntimeError("API did not become healthy")

    headers = {"X-API-Key": TOKEN}
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            if client.get(UI).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    else:
        raise RuntimeError("studio did not start")

    # 3. Create the production request: Arabic narration about the water cycle.
    project = client.post(f"{API}/projects", headers=headers,
                          json={"name": "Arabic Water Cycle Explainer",
                                "description": "Phase 2 production demonstration"}).json()
    with open(ROOT / "validation" / "evidence" / "arabic_narration_16k.wav", "rb") as handle:
        upload = client.post(f"{API}/projects/{project['id']}/assets", headers=headers,
                             files={"file": ("water_cycle_narration.wav", handle, "audio/wav")})
    upload.raise_for_status()
    asset = upload.json()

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
        shot("login_desktop_1280x900.png", "1280,900", f"{UI}/"),
        shot("command_center_1280x900.png", "1280,900", f"{UI}/?token={TOKEN}#/command"),
        shot("workflow_proposed_1280x900.png", "1280,900",
             f"{UI}/?token={TOKEN}#/workflows/{workflow_id}"),
    ]

    # 4. Review, approve and execute.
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
    shots.append(shot("workflow_preview_tall_1280x2000.png", "1280,2000",
                      f"{UI}/?token={TOKEN}#/workflows/{workflow_id}"))

    # 5. Collect per-stage timings from the workflow jobs.
    stages = {}
    for node_id, node in workflow_state["nodes"].items():
        if node.get("job_id"):
            job = client.get(f"{API}/jobs/{node['job_id']}", headers=headers).json()
            stages[node_id] = {
                "state": job["state"], "started_at": job["started_at"], "finished_at": job["finished_at"],
                "duration_s": (round((datetime.datetime.fromisoformat(job["finished_at"].replace("Z", "+00:00"))
                                       - datetime.datetime.fromisoformat(job["started_at"].replace("Z", "+00:00"))).total_seconds(), 1)
                                if job["started_at"] and job["finished_at"] else None),
                "error_code": job["error_code"],
            }

    # 6. Download and validate the final deliverable.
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
        f"returncode={decode.returncode}\nstdout:\n{decode.stdout}\nstderr:\n{decode.stderr}\n"
    )

    video_stream = next((s for s in metadata.get("streams", []) if s.get("codec_type") == "video"), {})
    audio_stream = next((s for s in metadata.get("streams", []) if s.get("codec_type") == "audio"), {})
    video_duration = float(video_stream.get("duration", 0) or 0)
    audio_duration = float(audio_stream.get("duration", 0) or 0)
    av_diff = round(video_duration - audio_duration, 3)

    frames = {}
    for label, second in (("intro", 1.5), ("caption", 6.0), ("caption_late", 20.0)):
        out = EV / f"frame_{label}.png"
        subprocess.run(["ffmpeg", "-y", "-ss", str(second), "-i", str(video_path), "-frames:v", "1", str(out)],
                       capture_output=True)
        if out.exists():
            image = Image.open(out).convert("RGB").resize((160, 90))
            frames[label] = {"stddev": [round(v, 1) for v in ImageStat.Stat(image).stddev],
                             "unique_colors": len(image.getcolors(maxcolors=1 << 20) or [])}

    # Captions, scenes and validation evidence.
    captions_scenes = client.get(f"{API}/assets/{result['captions_scenes_asset_id']}/download", headers=headers).json()
    (EV / "captions_scenes.json").write_text(json.dumps(captions_scenes, indent=2, ensure_ascii=False))
    srt_text = client.get(f"{API}/assets/{result['srt_asset_id']}/download", headers=headers).text
    (EV / "phrase_captions.srt").write_text(srt_text)
    validation = client.get(f"{API}/assets/{result['validation_asset_id']}/download", headers=headers).json()
    (EV / "validation_report.json").write_text(json.dumps(validation, indent=2, ensure_ascii=False))
    if result.get("raw_transcript_asset_id"):
        raw = client.get(f"{API}/assets/{result['raw_transcript_asset_id']}/download", headers=headers).content
        (EV / "raw_transcript.json").write_bytes(raw)

    concat_job = client.get(f"{API}/jobs/{workflow_state['nodes']['concat']['job_id']}", headers=headers).json()
    intro_s = float((concat_job.get("result") or {}).get("intro_s") or 0.0)
    scene_frames = {}
    for scene in captions_scenes["scenes"]:
        moment = intro_s + (float(scene["start"]) + float(scene["end"])) / 2
        out = EV / f"frame_scene_{scene['id']}.png"
        subprocess.run(["ffmpeg", "-y", "-ss", str(round(moment, 3)), "-i", str(video_path),
                       "-frames:v", "1", str(out)], capture_output=True)
        if out.exists():
            image = Image.open(out).convert("RGB").resize((160, 90))
            scene_frames[scene["id"]] = {"second": round(moment, 2), "kind": scene["kind"],
                                        "label": scene["label"],
                                        "stddev": [round(v, 1) for v in ImageStat.Stat(image).stddev],
                                        "unique_colors": len(image.getcolors(maxcolors=1 << 20) or [])}
    first_caption = captions_scenes["captions"][0]
    cap_moment = intro_s + (first_caption["start"] + first_caption["end"]) / 2
    cap_out = EV / "frame_caption.png"
    subprocess.run(["ffmpeg", "-y", "-ss", str(round(cap_moment, 3)), "-i", str(video_path),
                    "-frames:v", "1", str(cap_out)], capture_output=True)

    # Quality comparison against the pre-concat sources at full resolution.
    ssim = {}
    try:
        intro_asset = workflow_state["nodes"]["render_intro"]["outputs"][0]
        narr_asset = workflow_state["nodes"]["render_narrated"]["outputs"][0]
        for name, asset_id, start, duration in (
            ("intro", intro_asset, 0.0, 2.5),
            ("narration", narr_asset, intro_s, float(concat_job["result"].get("main_s") or 23.4)),
        ):
            source_path = EV / f"source_{name}.mp4"
            source_path.write_bytes(client.get(f"{API}/assets/{asset_id}/download", headers=headers).content)
            trim = (f"[0:v]trim=start={start:.3f}:duration={duration:.3f},setpts=PTS-STARTPTS[a];"
                    f"[1:v]trim=start=0:duration={duration:.3f},setpts=PTS-STARTPTS[b];"
                    "[a][b]ssim")
            ssim_run = subprocess.run(["ffmpeg", "-i", str(video_path), "-i", str(source_path),
                                       "-filter_complex", trim, "-an", "-f", "null", "-"],
                                      capture_output=True, text=True)
            all_match = re.search(r"All:([0-9.]+)", ssim_run.stderr)
            ssim[name] = {"ssim": float(all_match.group(1)) if all_match else None,
                          "returncode": ssim_run.returncode}
            source_path.unlink()
    except Exception as exc:  # noqa: BLE001 - quality evidence must not break the demo
        ssim["error"] = str(exc)[:200]

    report = {
        "environment": {"database": "PostgreSQL (pgserver)", "api": "uvicorn", "worker": "python -m app.worker",
                        "auth": "token + admin session (single-user first)"},
        "project": {"id": project["id"], "name": project["name"]},
        "asset": {"id": asset["id"], "name": asset["original_name"], "kind": asset["kind"]},
        "prompt": prompt,
        "workflow": {
            "id": workflow_id, "state": workflow_state["state"], "source": workflow_state["source"],
            "model": workflow_state["model"], "template": workflow_state["template"],
            "scene_source": workflow_state["plan"].get("scene_source"),
            "plan_scenes": [s["kind"] for s in workflow_state["plan"].get("scenes", [])],
            "nodes": workflow_state["nodes"], "plan_nodes": len(workflow_state["plan"]["nodes"]),
        },
        "stages": stages,
        "captions": {"count": len(captions_scenes["captions"]),
                     "timing_method": captions_scenes["timing_method"],
                     "srt_bytes": len(srt_text.encode("utf-8"))},
        "scenes": [{"id": s["id"], "kind": s["kind"], "label": s["label"],
                    "start": s["start"], "end": s["end"], "timing_method": s["timing_method"]}
                   for s in captions_scenes["scenes"]],
        "deliverable": {
            "video_asset_id": video_id, "srt_asset_id": result["srt_asset_id"],
            "captions_scenes_asset_id": result["captions_scenes_asset_id"],
            "validation": validation,
            "video_bytes": video_path.stat().st_size,
            "duration_s": metadata.get("format", {}).get("duration"),
            "video_duration_s": video_duration, "audio_duration_s": audio_duration,
            "av_diff_s": av_diff,
            "video_bitrate": int(video_stream.get("bit_rate", 0) or 0),
            "audio_bitrate": int(audio_stream.get("bit_rate", 0) or 0),
            "streams": [{"type": s.get("codec_type"), "codec": s.get("codec_name"),
                         "width": s.get("width"), "height": s.get("height"),
                         "duration": s.get("duration"), "bit_rate": s.get("bit_rate")}
                        for s in metadata.get("streams", [])],
            "decode_returncode": decode.returncode,
            "decode_problems": [line for line in decode.stderr.splitlines() if "error" in line.lower()][:5],
            "frames": frames, "scene_frames": scene_frames, "ssim_vs_source": ssim,
        },
        "screenshots": shots,
    }
    report["verdict"] = bool(
        workflow_state["state"] == "completed"
        and validation["valid"] is True
        and decode.returncode == 0
        and not report["deliverable"]["decode_problems"]
        and abs(av_diff) <= 0.15
        and len(captions_scenes["scenes"]) == 4
        and len(captions_scenes["captions"]) >= 6
        and all(not f["stddev"] or max(f["stddev"]) > 3 for f in frames.values())
        and all(not f["stddev"] or max(f["stddev"]) > 3 for f in scene_frames.values())
    )
    (EV / "demo_results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))

    lines = ["# Phase 2 corrected production demonstration", "",
             f"- database: PostgreSQL, API + independent worker, single-user auth",
             f"- workflow: {workflow_state['source']} / {workflow_state['model']} -> {workflow_state['state']}",
             f"- scenes: {len(report['scenes'])} ({', '.join(s['kind'] for s in report['scenes'])})",
             f"- captions: {report['captions']['count']} phrases ({report['captions']['timing_method']})",
             f"- nodes: {', '.join(f'{k}:{v['state']}' for k, v in workflow_state['nodes'].items())}",
             f"- stages: {', '.join(f'{k}={v['duration_s']}s' for k, v in stages.items() if v['duration_s'] is not None)}",
             f"- A/V: video {video_duration:.3f}s, audio {audio_duration:.3f}s, diff {av_diff}s",
             f"- bitrate: video {report['deliverable']['video_bitrate']} bps, audio {report['deliverable']['audio_bitrate']} bps",
             f"- decode rc={decode.returncode}, problems={report['deliverable']['decode_problems'] or 'none'}",
             f"- SSIM vs source: {ssim}",
             f"- screenshots: {len(shots)}",
             f"- verdict: {'PASS' if report['verdict'] else 'FAIL'}"]
    (EV / "summary.md").write_text("\n".join(lines))
    print("\n".join(lines))
finally:
    for proc in procs:
        proc.terminate()
    time.sleep(2)
    for proc in procs:
        if proc.poll() is None:
            proc.kill()

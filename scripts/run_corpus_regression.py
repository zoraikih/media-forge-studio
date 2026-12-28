#!/usr/bin/env python3
"""MEDIA FORGE — 5-domain regression corpus (Phase 3 exit criterion #2).

Runs the real vertical slice (PostgreSQL, token auth, independent worker, real
engines) on five registered domains in two languages, then a per-domain
negative control: one known-bad variant derived from that domain's own
artifact must fail the gate set. No mocks.

Evidence: evidence/corpus_regression/{manifest.json, <domain>/..., negatives.json}
Usage: venvs/backend/bin/python scripts/run_corpus_regression.py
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

ROOT = Path("/home/z/my-project/media-forge")
BACKEND = ROOT / "backend"
NARRATION = ROOT / "validation" / "corpus" / "narration"
EV = ROOT / "evidence" / "corpus_regression"
API = "http://127.0.0.1:8000/api/v1"
TOKEN = "corpus-token-phase3"
ADMIN_USER = "corpus-admin"
ADMIN_PASSWORD = "corpus-password-phase3"

sys.path.insert(0, str(BACKEND))

DOMAIN_LANGUAGE = {
    "water_cycle": "ar", "photosynthesis": "en", "solar_system": "ar",
    "rock_cycle": "en", "states_of_matter": "ar",
}

# domain -> prompt
DOMAINS = [
    ("water_cycle", "Create an Arabic educational video about the water cycle"),
    ("photosynthesis", "Create a video about photosynthesis"),
    ("solar_system", "أنشئ فيديو عن المجموعة الشمسية"),
    ("rock_cycle", "Create a video about the rock cycle"),
    ("states_of_matter", "أنشئ فيديو عن حالات المادة"),
]

EV.mkdir(parents=True, exist_ok=True)
server = pgserver.get_server(EV / "pgdata")
storage = Path(tempfile.mkdtemp(prefix="mediaforge-corpus-"))

env = os.environ.copy()
env.update({
    "PATH": str(ROOT / "venvs" / "backend" / "bin") + ":" + os.environ.get("PATH", ""),
    "MEDIAFORGE_DATABASE_URL": server.get_uri(),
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
    # O5 minimum, enforced at boot outside dev/test
    "MEDIAFORGE_RATE_LIMIT_ENABLED": "true",
    "MEDIAFORGE_SIGNED_URL_SECRET": "corpus-signing-secret-not-for-production",
    "MEDIAFORGE_MALWARE_SCAN_MODE": "if_available",
})

procs: list[subprocess.Popen] = []


def start(cmd, cwd, log_name, extra_env=None):
    handle = open(EV / log_name, "w")
    proc = subprocess.Popen(cmd, cwd=cwd, env={**env, **(extra_env or {})},
                            stdout=handle, stderr=subprocess.STDOUT)
    procs.append(proc)
    return proc


def wait_api(client) -> None:
    deadline = time.time() + 120
    while time.time() < deadline:
        try:
            if client.get(f"{API}/health").status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise RuntimeError("API did not become healthy")


def download(client, asset_id: str) -> bytes:
    response = client.get(f"{API}/assets/{asset_id}/download", headers=HEADERS)
    response.raise_for_status()
    return response.content


def video_metrics(path: Path) -> dict:
    probe = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                            "-show_format", "-show_streams", str(path)],
                           capture_output=True, text=True)
    meta = json.loads(probe.stdout) if probe.returncode == 0 else {}
    video = next((s for s in meta.get("streams", []) if s.get("codec_type") == "video"), {})
    audio = next((s for s in meta.get("streams", []) if s.get("codec_type") == "audio"), {})
    dv = float(video.get("duration", 0) or 0)
    da = float(audio.get("duration", 0) or 0)
    decode = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"],
                            capture_output=True, text=True)
    return {
        "bytes": path.stat().st_size,
        "video_duration_s": round(dv, 3), "audio_duration_s": round(da, 3),
        "av_diff_s": round(dv - da, 3),
        "video_bitrate": int(video.get("bit_rate", 0) or 0),
        "audio_bitrate": int(audio.get("bit_rate", 0) or 0),
        "width": video.get("width"), "height": video.get("height"),
        "fps": video.get("r_frame_rate"), "pix_fmt": video.get("pix_fmt"),
        "video_codec": video.get("codec_name"), "audio_codec": audio.get("codec_name"),
        "decode_returncode": decode.returncode,
    }


def make_negative(domain: str, video: Path, captions: Path, workdir: Path) -> tuple[str, Path, Path | None]:
    """Return (defect_label, defective_video, captions_for_this_defect).

    Each negative control is derived from the domain's own artifact so the
    measured sensitivity is per-domain, not a single global sample.
    """
    workdir.mkdir(parents=True, exist_ok=True)
    defect = {
        "water_cycle": "audio_stripped",
        "photosynthesis": "captions_removed",
        "solar_system": "av_mismatch",
        "rock_cycle": "static_card",
        "states_of_matter": "wrong_caption_language",
    }[domain]
    out = workdir / f"{domain}_{defect}.mp4"

    if defect == "audio_stripped":
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-an",
                        "-c:v", "copy", str(out)], check=True, capture_output=True)
        return defect, out, captions

    if defect == "captions_removed":
        empty = workdir / "empty.srt"
        empty.write_text("")
        shutil.copy(video, out)
        return defect, out, empty

    if defect == "av_mismatch":
        # Keep the video, shorten the audio to five seconds.
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video),
                        "-map", "0:v", "-map", "0:a", "-c:v", "copy",
                        "-af", "atrim=0:5,asetpts=N/SR/TB", "-c:a", "aac", str(out)],
                       check=True, capture_output=True)
        return defect, out, captions

    if defect == "static_card":
        frame = workdir / "frame.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "1", "-i", str(video),
                        "-frames:v", "1", str(frame)], check=True, capture_output=True)
        duration = json.loads(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "json", str(video)], capture_output=True, text=True).stdout
        )["format"]["duration"]
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(frame),
                        "-i", str(video), "-t", duration, "-r", "30",
                        "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-crf", "18",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)],
                       check=True, capture_output=True)
        return defect, out, captions

    # wrong_caption_language: captions from a domain in the other language
    candidates = [d for d, _prompt in DOMAINS
                  if DOMAIN_LANGUAGE[d] != DOMAIN_LANGUAGE[domain]
                  and (EV / d / "phrase_captions.srt").exists()]
    if not candidates:
        raise RuntimeError("no caption track in the other language is available yet")
    other = candidates[0]
    swapped = workdir / f"{other}_captions.srt"
    shutil.copy(EV / other / "phrase_captions.srt", swapped)
    shutil.copy(video, out)
    return defect, out, swapped


HEADERS = {"X-API-Key": TOKEN}


def main() -> int:
    from app.engines.ffmpeg import FFmpegAdapter

    only = None
    if "--only" in sys.argv:
        only = set(sys.argv[sys.argv.index("--only") + 1].split(","))
    manifest_path = EV / "manifest.json"
    negatives_path = EV / "negatives.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    negatives = json.loads(negatives_path.read_text()) if negatives_path.exists() else {}

    start([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
          BACKEND, "api.log")
    start([sys.executable, "-m", "app.worker"], BACKEND, "worker.log",
          {"MEDIAFORGE_WORKER_ID": "corpus-worker-1"})
    client = httpx.Client(timeout=180, headers=HEADERS)
    wait_api(client)

    posture = client.get(f"{API}/meta").json()
    (EV / "security_posture.json").write_text(json.dumps(posture, indent=2, ensure_ascii=False))

    project = client.post(f"{API}/projects", headers=HEADERS,
                         json={"name": "Regression Corpus",
                               "description": "5 domains / 2 languages (Phase 3 exit criterion)"}).json()

    # Upload every narration first: the plan endpoint requires an asset id.
    assets: dict[str, str] = {}
    for domain, _prompt in DOMAINS:
        with open(NARRATION / f"{domain}.wav", "rb") as handle:
            upload = client.post(f"{API}/projects/{project['id']}/assets", headers=HEADERS,
                                 files={"file": (f"{domain}_narration.wav", handle, "audio/wav")})
        upload.raise_for_status()
        assets[domain] = upload.json()["id"]

    # O1 on the new pack set: unplanned domains must still be refused loudly.
    refusals = []
    for prompt in ("How to cook pasta perfectly", "فيديو عن الطبخ",
                   "Quantum computing introduction",
                   "Football match highlights reel", "City timelapse montage"):
        response = client.post(f"{API}/projects/{project['id']}/workflows/plan", headers=HEADERS,
                               json={"prompt": prompt, "asset_id": assets["water_cycle"], "use_ai": False})
        refusals.append({"prompt": prompt, "status": response.status_code,
                         "code": (response.json().get("error") or {}).get("code")})
    (EV / "o1_refusals.json").write_text(json.dumps(refusals, indent=2, ensure_ascii=False))

    adapter = FFmpegAdapter()

    def negative_control(domain: str, record: dict) -> None:
        """Run the domain's own known-bad variant through the same gate set."""
        target = EV / domain
        video_path = target / "final_video.mp4"
        if not video_path.exists() or not record.get("plan"):
            return
        workdir = target / "negative"
        try:
            defect, bad_video, bad_captions = make_negative(
                domain, video_path, target / "phrase_captions.srt", workdir)
            captions_scenes = json.loads((target / "captions_scenes.json").read_text())
            negative = adapter.run(
                "validate", {"quality": dict(record["plan"]["quality"]),
                             "scenes": [{"id": s["id"], "kind": s["kind"]}
                                        for s in captions_scenes["scenes"]]},
                bad_video, workdir, threading.Event(), lambda _m: None,
                extra_inputs={"captions": bad_captions,
                              "captions_scenes": target / "captions_scenes.json"})
            checks = negative.metadata["checks"]
            negatives[domain] = {"defect": defect,
                                 "failed": [c["check"] for c in checks if not c["ok"]],
                                 "total": len(checks), "valid": negative.metadata["valid"]}
        except Exception as exc:  # noqa: BLE001 - record the failure, never hide it
            negatives[domain] = {"defect": "unknown", "error": f"{exc.__class__.__name__}: {exc}"}
        (EV / "negatives.json").write_text(json.dumps(negatives, indent=2, ensure_ascii=False))

    for domain, prompt in DOMAINS:
        if only is not None and domain not in only:
            record = manifest.get(domain) or {}
            if (record.get("workflow") or {}).get("state") == "completed":
                print(f"{domain}: kept from a previous run")
                if domain not in negatives:
                    negative_control(domain, record)
                continue

        target = EV / domain
        target.mkdir(exist_ok=True)
        record: dict = {"prompt": prompt}
        asset_id = assets[domain]
        record["narration_asset_id"] = asset_id

        planned = client.post(f"{API}/projects/{project['id']}/workflows/plan", headers=HEADERS,
                              json={"prompt": prompt, "asset_id": asset_id, "use_ai": False})
        if planned.status_code != 201:
            record["planning_error"] = planned.json()
            manifest[domain] = record
            continue
        workflow = planned.json()
        record["plan"] = {
            "scene_pack": workflow["plan"].get("scene_pack"),
            "language": workflow["plan"]["language"],
            "scenes": [{"id": s["id"], "kind": s["kind"], "label": s["label"]} for s in workflow["plan"]["scenes"]],
            "captions_policy": workflow["plan"]["captions"],
            "quality": workflow["plan"]["quality"],
        }
        workflow_id = workflow["id"]

        client.post(f"{API}/workflows/{workflow_id}/approve", headers=HEADERS).raise_for_status()
        client.post(f"{API}/workflows/{workflow_id}/execute", headers=HEADERS).raise_for_status()
        deadline = time.time() + 900
        state = {}
        while time.time() < deadline:
            state = client.get(f"{API}/workflows/{workflow_id}", headers=HEADERS).json()
            if state["state"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(3)
        record["workflow"] = {"id": workflow_id, "state": state["state"],
                              "error": state.get("error_message")}
        if state["state"] != "completed":
            manifest[domain] = record
            continue

        result = state["result"]
        video_path = target / "final_video.mp4"
        video_path.write_bytes(download(client, result["video_asset_id"]))
        srt_text = download(client, result["srt_asset_id"]).decode("utf-8")
        (target / "phrase_captions.srt").write_text(srt_text)
        captions_scenes = json.loads(download(client, result["captions_scenes_asset_id"]))
        (target / "captions_scenes.json").write_text(json.dumps(captions_scenes, indent=2, ensure_ascii=False))
        validation = json.loads(download(client, result["validation_asset_id"]))
        (target / "validation_report.json").write_text(json.dumps(validation, indent=2, ensure_ascii=False))

        stages = {}
        for node_id, node in state["nodes"].items():
            if node.get("job_id"):
                job = client.get(f"{API}/jobs/{node['job_id']}", headers=HEADERS).json()
                stages[node_id] = {"state": job["state"],
                                   "runtime_seconds": (job.get("result") or {}).get("runtime_seconds"),
                                   "error_code": job["error_code"]}
        failed = [c["check"] for c in validation.get("checks", []) if not c["ok"]]
        record.update({
            "stages": stages,
            "ledger": result.get("ledger"),
            "video": video_metrics(video_path),
            "captions": {"count": len(captions_scenes["captions"]),
                         "language_confidences": [c.get("confidence") for c in captions_scenes["captions"]],
                         "needs_review": sum(1 for c in captions_scenes["captions"] if c.get("needs_review")),
                         "lexicon_corrections": captions_scenes.get("lexicon_corrections", []),
                         "timing_method": captions_scenes.get("timing_method"),
                         "sample": captions_scenes["captions"][:2]},
            "scenes": [{"id": s["id"], "kind": s["kind"], "start": s["start"], "end": s["end"],
                         "timing_method": s["timing_method"]} for s in captions_scenes["scenes"]],
            "gates": {"total": len(validation.get("checks", [])), "failed": failed,
                      "valid": validation.get("valid")},
            "asr_text": " ".join(c["text"] for c in captions_scenes["captions"]),
        })
        manifest[domain] = record
        (EV / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))

        # Per-domain negative control on the domain's own artifact.
        negative_control(domain, record)

    summary = {
        "segments": len(manifest),
        "completed": sum(1 for r in manifest.values()
                         if (r.get("workflow") or {}).get("state") == "completed"),
        "languages": sorted({r["plan"]["language"] for r in manifest.values() if r.get("plan")}),
        "domains": sorted(manifest),
        "all_gates_green": all((r.get("gates") or {}).get("valid") is True
                               and not (r.get("gates") or {}).get("failed")
                               for r in manifest.values() if (r.get("workflow") or {}).get("state") == "completed"),
        "o1_refused": sum(1 for r in refusals if r["code"] == "domain_not_planned"),
        "negatives": negatives,
        "security_posture": posture,
    }
    (EV / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        for proc in procs:
            proc.terminate()

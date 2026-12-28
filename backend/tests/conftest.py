"""Shared pytest fixtures for the MEDIA FORGE backend suite.

Fixtures generate real media with ffmpeg, upload through the real API and wait
on the real job runner. No engine is mocked; only the AI planner is off by
default (use_ai=False) so tests are deterministic and offline.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BACKEND_DIR.resolve().parents[1]
EVIDENCE_DIR = PROJECT_DIR / "validation" / "evidence"


def tempdir() -> str:
    import tempfile

    return tempfile.gettempdir()


FIXTURE_DIR = Path(os.environ.get("MF_FIXTURE_DIR", Path(tempdir()) / "mediaforge-fixtures"))


def _run(args: list[str], **kwargs) -> None:
    subprocess.run(args, check=True, capture_output=True, **kwargs)


def _build_fixtures() -> tuple[Path, Path]:
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    sample_video = FIXTURE_DIR / "sample.mp4"
    sample_audio = FIXTURE_DIR / "sample.wav"
    evidence_video = EVIDENCE_DIR / "sample_1080p_5s.mp4"
    if evidence_video.exists():
        shutil.copyfile(evidence_video, sample_video)
    if not sample_video.exists():
        _run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
            "-t", "5", "-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
            "-shortest", str(sample_video),
        ])
    if not sample_audio.exists():
        _run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000",
            "-t", "3", "-c:a", "pcm_s16le", str(sample_audio),
        ])
    return sample_video, sample_audio


SAMPLE_VIDEO, SAMPLE_AUDIO = _build_fixtures()

# Real Arabic narration used by the workflow tests (recorded during Phase 0/2).
_ARABIC_CANDIDATES = [
    EVIDENCE_DIR / "arabic_narration_16k.wav",
    EVIDENCE_DIR / "arabic_narration.mp3",
    EVIDENCE_DIR / "arabic_espeak_16k.wav",
]
ARABIC_AUDIO = next((p for p in _ARABIC_CANDIDATES if p.exists()), None)
if ARABIC_AUDIO is None:
    ARABIC_AUDIO = FIXTURE_DIR / "arabic_fallback.wav"
    if not ARABIC_AUDIO.exists():
        text = EVIDENCE_DIR / "arabic_text.txt"
        words = text.read_text(encoding="utf-8").split() if text.exists() else ["دورة", "الماء"]
        _run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=16000",
            "-t", "8", "-c:a", "pcm_s16le", str(ARABIC_AUDIO),
        ])

# Environment must be set BEFORE the application is imported.
_SESSION_TMP = Path(tempdir()) / f"mediaforge-test-{uuid.uuid4().hex[:8]}"
_SESSION_TMP.mkdir(parents=True, exist_ok=True)
os.environ["MEDIAFORGE_ENV"] = "test"
os.environ["MEDIAFORGE_AUTH_MODE"] = "none"
os.environ["MEDIAFORGE_JOB_RUNNER_ENABLED"] = "true"
os.environ["MEDIAFORGE_DATABASE_URL"] = f"sqlite:///{_SESSION_TMP / 'test.db'}"
os.environ["MEDIAFORGE_STORAGE_ROOT"] = str(_SESSION_TMP / "storage")
os.environ["MEDIAFORGE_UPLOAD_MAX_BYTES"] = str(50 * 1024 * 1024)
os.environ["MEDIAFORGE_PROJECT_QUOTA_BYTES"] = str(max(SAMPLE_VIDEO.stat().st_size, SAMPLE_AUDIO.stat().st_size) + 4096)
os.environ["MEDIAFORGE_MODELS_DIR"] = str(PROJECT_DIR / "models")
os.environ["MEDIAFORGE_REMOTION_PROJECT_DIR"] = str(PROJECT_DIR / "validation" / "remotion")
os.environ["MEDIAFORGE_MANIM_BIN"] = str(PROJECT_DIR / "venvs" / "manim" / "bin" / "manim")
os.environ["MEDIAFORGE_MANIM_SCENE_FILE"] = str(PROJECT_DIR / "validation" / "manim" / "scene.py")
os.environ["MEDIAFORGE_AI_PLANNER_ENABLED"] = "true"
os.environ["PATH"] = f"{Path('/home/z/.venv/bin')}:{os.environ.get('PATH', '')}"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def project_id(client) -> str:
    response = client.post("/api/v1/projects", json={"name": f"Fixture Project {uuid.uuid4().hex[:6]}"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def upload_asset(client, project_id: str, path: Path | None = None,
                 filename: str = "sample.mp4"):
    path = path or SAMPLE_VIDEO
    content_types = {
        ".mp4": "video/mp4", ".wav": "audio/wav", ".mp3": "audio/mpeg",
        ".txt": "text/plain", ".json": "application/json", ".srt": "application/x-subrip",
    }
    ext = pathlib.Path(filename).suffix.lower()
    with open(path, "rb") as handle:
        return client.post(
            f"/api/v1/projects/{project_id}/assets",
            files={"file": (filename, handle, content_types.get(ext, "application/octet-stream"))},
        )


TERMINAL_JOB_STATES = {"completed", "failed", "cancelled"}


def wait_for_state(client, job_id: str, timeout: float = 900.0, interval: float = 1.0) -> dict:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        response = client.get(f"/api/v1/jobs/{job_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["state"] in TERMINAL_JOB_STATES:
            return last
        time.sleep(interval)
    raise AssertionError(f"job {job_id} did not finish in {timeout}s (state={last and last['state']})")


def run_workflow_until_terminal(client, workflow_id: str, timeout: float = 1500.0,
                                interval: float = 2.0) -> dict:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        response = client.get(f"/api/v1/workflows/{workflow_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last.get("finished_at") is not None:
            return last
        time.sleep(interval)
    raise AssertionError(f"workflow {workflow_id} did not finish in {timeout}s (state={last and last['state']})")


__all__ = [
    "ARABIC_AUDIO", "SAMPLE_AUDIO", "SAMPLE_VIDEO", "client", "project_id",
    "run_workflow_until_terminal", "upload_asset", "wait_for_state",
]

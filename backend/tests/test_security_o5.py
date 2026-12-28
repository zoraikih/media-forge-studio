"""O5 security minimum: rate limiting, OIDC, malware scanning, signed URLs.

Every test exercises the real code path: a real TCP clamd conversation, a real
HTTP JWKS endpoint, a real S3 emulator (moto) and an independent SigV4 check.
Nothing is asserted that the environment cannot actually demonstrate.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import httpx
import io
import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.ratelimit import RateLimitMiddleware, TokenBucketStore
from app.services.malware import ClamAVScanner, HeuristicScanner, scan_upload
from app.services.oidc import reset_oidc_verifiers
from app.services.signed_urls import issue_download_url, verify_local_signature
from app.services.storage import S3Storage, StorageError


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
@contextlib.contextmanager
def settings_env(**kwargs):
    """Temporarily set MEDIAFORGE_* environment variables and reset caches."""
    saved: dict[str, str | None] = {}
    for key, value in kwargs.items():
        name = "MEDIAFORGE_" + key.upper()
        saved[name] = os.environ.get(name)
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = str(value)
    get_settings.cache_clear()
    reset_oidc_verifiers()
    try:
        yield get_settings()
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        get_settings.cache_clear()
        reset_oidc_verifiers()


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _upload(client, project_id, filename="sample.wav", payload=b"", content_type="audio/wav"):
    return client.post(
        f"/api/v1/projects/{project_id}/assets",
        files={"file": (filename, io.BytesIO(payload), content_type)},
    )


def _wav_bytes(payload: bytes = b"") -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        frames = payload or b"\x00\x00" * 400
        if len(frames) % 2:
            frames += b"\x00"
        handle.writeframes(frames)
    return buffer.getvalue()


# --------------------------------------------------------------------------
# O5-a rate limiting
# --------------------------------------------------------------------------
def test_token_bucket_allows_burst_then_refills():
    store = TokenBucketStore()
    capacity, refill = 3, 1.0
    decisions = [store.hit("ip:1", capacity, refill, now=100.0) for _ in range(4)]
    assert [d.allowed for d in decisions] == [True, True, True, False]
    assert decisions[-1].remaining == 0 and decisions[-1].retry_after_seconds == 1
    # One second later exactly one token refilled.
    later = store.hit("ip:1", capacity, refill, now=101.0)
    assert later.allowed is True
    assert later.remaining == 0
    # Buckets are independent per identity.
    assert store.hit("ip:2", capacity, refill, now=101.0).allowed is True


def test_rate_limit_middleware_returns_429_with_headers():
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware)

    @app.get("/api/v1/ping")
    def ping():
        return {"ok": True}

    with settings_env(rate_limit_enabled="true", rate_limit_burst="3",
                      rate_limit_requests="3", rate_limit_window_seconds="3",
                      rate_limit_exempt_paths="/api/v1/health"):
        client = TestClient(app)
        for _ in range(3):
            assert client.get("/api/v1/ping").status_code == 200
        limited = client.get("/api/v1/ping")
        assert limited.status_code == 429
        assert limited.headers["retry-after"] == "1"
        assert limited.headers["ratelimit-limit"] == "3"
        assert limited.headers["ratelimit-remaining"] == "0"
        body = limited.json()
        assert body["error"]["code"] == "rate_limited"
        assert body["error"]["details"]["retry_after_seconds"] == 1


def test_exempt_paths_are_not_rate_limited():
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware)

    @app.get("/api/v1/health")
    def health():
        return {"status": "ok"}

    with settings_env(rate_limit_enabled="true", rate_limit_burst="2",
                      rate_limit_requests="2", rate_limit_window_seconds="3600"):
        client = TestClient(app)
        for _ in range(5):
            assert client.get("/api/v1/health").status_code == 200


def test_rate_limit_is_off_by_default_and_meta_reports_it(client):
    with settings_env(rate_limit_enabled=None):
        assert get_settings().rate_limit_enabled is False
    # The real app's /meta exposes the posture instead of assuming it. The
    # session client is reused: entering a new lifespan would stop the
    # session-wide in-process job runner the workflow tests depend on.
    meta = client.get("/api/v1/meta").json()
    assert meta["rate_limit_enabled"] is False
    assert meta["malware_scan_mode"] == "if_available"
    assert meta["signed_url_backend"] == "local"


def test_prod_refuses_to_boot_without_the_minimum():
    complete = dict(
        env="prod", auth_mode="token", auth_token="x", rate_limit_enabled=True,
        signed_url_secret="s", malware_scan_mode="required",
    )
    with pytest.raises(RuntimeError, match="RATE_LIMIT"):
        Settings(**{**complete, "rate_limit_enabled": False}).ensure_deployment_safety()
    with pytest.raises(RuntimeError, match="SIGNED_URL_SECRET"):
        Settings(**{**complete, "signed_url_secret": None}).ensure_deployment_safety()
    with pytest.raises(RuntimeError, match="MALWARE_SCAN"):
        Settings(**{**complete, "malware_scan_mode": "off"}).ensure_deployment_safety()
    with pytest.raises(RuntimeError, match="S3_BUCKET"):
        Settings(**{**complete, "storage_backend": "s3", "s3_bucket": None}
                 ).ensure_deployment_safety()
    # The complete minimum boots.
    Settings(**complete).ensure_deployment_safety()


# --------------------------------------------------------------------------
# O5-b OIDC
# --------------------------------------------------------------------------
class _OIDCServer(threading.Thread):
    """Real HTTP OIDC provider: JWKS + discovery document."""

    def __init__(self, jwks: dict, issuer_port: int):
        super().__init__(daemon=True)
        self.jwks = jwks
        self.issuer = f"http://127.0.0.1:{issuer_port}"
        handler = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/jwks.json":
                    payload = json.dumps(handler.jwks).encode()
                elif self.path == "/.well-known/openid-configuration":
                    payload = json.dumps({
                        "issuer": handler.issuer,
                        "jwks_uri": f"{handler.issuer}/jwks.json",
                    }).encode()
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):  # silence
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", issuer_port), Handler)

    def run(self):
        self.httpd.serve_forever()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _b64url_uint(value: int) -> str:
    data = value.to_bytes((value.bit_length() + 7) // 8 or 1, "big")
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


@pytest.fixture()
def oidc_provider():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    numbers = key.public_key().public_numbers()
    jwks = {"keys": [{
        "kty": "RSA", "kid": "test-key-1", "use": "sig", "alg": "RS256",
        "n": _b64url_uint(numbers.n), "e": _b64url_uint(numbers.e),
    }]}
    server = _OIDCServer(jwks, _free_port())
    server.start()
    time.sleep(0.2)
    private_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    yield {"server": server, "pem": private_pem, "kid": "test-key-1"}
    server.stop()


def _mint(pem, issuer, audience, *, claims=None, expires_in=300, kid="test-key-1"):
    now = int(time.time())
    payload = {
        "iss": issuer, "aud": audience, "sub": "user-1",
        "iat": now, "exp": now + expires_in,
        "preferred_username": "alice", "roles": ["viewer"],
    }
    payload.update(claims or {})
    return jwt.encode(payload, pem, algorithm="RS256", headers={"kid": kid})


def test_oidc_valid_token_is_accepted_and_role_mapped(oidc_provider, client):
    issuer = oidc_provider["server"].issuer
    token = _mint(oidc_provider["pem"], issuer, "mediaforge",
                  claims={"roles": ["mediaforge-admin"]})
    with settings_env(auth_mode="oidc", oidc_issuer=issuer,
                      oidc_jwks_url=f"{issuer}/jwks.json",
                      oidc_audience="mediaforge"):
        response = client.get("/api/v1/auth/me",
                              headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["mode"] == "oidc"
        assert body["subject"] == "alice"
        assert body["role"] == "admin"
        assert body["user"] is None


def test_oidc_rejects_bad_audience_expiry_and_tampering(oidc_provider, client):
    issuer = oidc_provider["server"].issuer
    jwks = f"{issuer}/jwks.json"
    good = _mint(oidc_provider["pem"], issuer, "mediaforge")
    wrong_aud = _mint(oidc_provider["pem"], issuer, "other-app")
    expired = _mint(oidc_provider["pem"], issuer, "mediaforge", expires_in=-60)
    tampered = good[:-6] + ("AAAAAA" if not good.endswith("AAAAAA") else "BBBBBB")

    with settings_env(auth_mode="oidc", oidc_issuer=issuer, oidc_jwks_url=jwks,
                      oidc_audience="mediaforge"):
        for token in (wrong_aud, expired, tampered):
            response = client.get("/api/v1/auth/me",
                                 headers={"Authorization": f"Bearer {token}"})
            assert response.status_code == 401, token
            assert response.json()["error"]["code"] == "unauthorized"
        assert client.get("/api/v1/auth/me").status_code == 401


def test_oidc_mode_does_not_fall_back_to_the_static_token(oidc_provider, client):
    issuer = oidc_provider["server"].issuer
    with settings_env(auth_mode="oidc", oidc_issuer=issuer,
                      oidc_jwks_url=f"{issuer}/jwks.json",
                      oidc_audience="mediaforge",
                      auth_token="leaked-static-token"):
        response = client.get("/api/v1/auth/me",
                              headers={"x-api-key": "leaked-static-token"})
        assert response.status_code == 401


def test_oidc_federation_alongside_local_tokens(oidc_provider, client):
    issuer = oidc_provider["server"].issuer
    token = _mint(oidc_provider["pem"], issuer, "mediaforge")
    with settings_env(auth_mode="token", auth_token="local-admin",
                      oidc_enabled="true", oidc_issuer=issuer,
                      oidc_jwks_url=f"{issuer}/jwks.json",
                      oidc_audience="mediaforge"):
        static = client.get("/api/v1/auth/me", headers={"x-api-key": "local-admin"})
        assert static.status_code == 200 and static.json()["role"] == "admin"
        federated = client.get("/api/v1/auth/me",
                               headers={"Authorization": f"Bearer {token}"})
        assert federated.status_code == 200
        assert federated.json()["mode"] == "oidc"


# --------------------------------------------------------------------------
# O5-c malware scanning
# --------------------------------------------------------------------------
class _FakeClamd(threading.Thread):
    """Speaks the clamd INSTREAM protocol over a real TCP socket."""

    def __init__(self, response: bytes, command_ok: bool = True):
        super().__init__(daemon=True)
        self.response = response
        self.command_ok = command_ok
        self.port = _free_port()
        self.ready = threading.Event()
        self.received = b""

    def run(self):
        with socket.socket() as server:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind(("127.0.0.1", self.port))
            server.listen(1)
            self.ready.set()
            conn, _ = server.accept()
            with conn:
                command = b""
                while not command.endswith(b"\0"):
                    command += conn.recv(64)
                if b"PING" in command:
                    conn.sendall(b"PONG\0" if self.command_ok else b"UNKNOWN\0")
                    return
                while True:
                    header = conn.recv(4)
                    if len(header) < 4:
                        break
                    (length,) = struct.unpack("!I", header)
                    if length == 0:
                        break
                    remaining = length
                    while remaining:
                        chunk = conn.recv(min(remaining, 65536))
                        if not chunk:
                            break
                        self.received += chunk
                        remaining -= len(chunk)
                conn.sendall(self.response)


def test_clamd_instream_protocol_clean_and_infected():
    for response, expected_status in (
        (b"stream: OK\0", "clean"),
        (b"stream: Win.Test.EICAR_HDB-1 FOUND\0", "infected"),
    ):
        server = _FakeClamd(response)
        server.start()
        assert server.ready.wait(2)
        result = ClamAVScanner("127.0.0.1", server.port, timeout=5).scan(b"abc")
        assert result.status == expected_status
        assert result.engine == "clamav"
        assert result.assurance == "full"
        assert server.received == b"abc"
        if expected_status == "infected":
            assert result.signature == "Win.Test.EICAR_HDB-1"


def test_clamd_unreachable_is_reported_not_guessed():
    result = ClamAVScanner("127.0.0.1", 1, timeout=1).scan(b"abc")
    assert result.status == "unavailable"
    assert result.assurance == "none"


def test_heuristic_flags_embedded_executable_payload():
    infected = HeuristicScanner().scan(b"RIFF....WAVE" + b"This program cannot be run in DOS mode")
    assert infected.status == "infected"
    assert infected.signature == "embedded-pe"
    clean = HeuristicScanner().scan(b"RIFF....WAVE" + b"\x00\x00" * 32)
    assert clean.status == "clean"
    assert clean.assurance == "limited"


def test_upload_rejected_when_infected(client, project_id):
    payload = _wav_bytes(b"MZ\x90\x00" + b"\x00\x00" * 200)
    response = _upload(client, project_id, payload=payload)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "malware_detected"
    # Rejected bytes never become an asset.
    listing = client.get(f"/api/v1/projects/{project_id}/assets").json()
    assert all(a["original_name"] != "sample.wav" for a in listing)


def test_upload_records_the_scan_it_actually_performed(client, project_id):
    response = _upload(client, project_id, payload=_wav_bytes())
    assert response.status_code == 201, response.text
    scan = response.json()["metadata"]["malware_scan"]
    # No clamd here: the outcome must say "limited", never pretend "full".
    assert scan["assurance"] == "limited"
    assert scan["engine"] == "heuristic-static"
    assert scan["status"] == "clean"
    assert "clamd" in scan["degraded_engine"]


def test_required_mode_fails_closed_without_an_engine(client, project_id):
    with settings_env(malware_scan_mode="required", clamav_port="1"):
        response = _upload(client, project_id, payload=_wav_bytes())
        assert response.status_code == 503, response.text
        assert response.json()["error"]["code"] == "malware_scanner_unavailable"


def test_off_mode_allows_and_records_off(client, project_id):
    with settings_env(malware_scan_mode="off"):
        response = _upload(client, project_id, payload=_wav_bytes())
        assert response.status_code == 201, response.text
        assert response.json()["metadata"]["malware_scan"]["status"] == "off"


def test_scan_policy_is_observable():
    with settings_env(malware_scan_mode="required"):
        assert get_settings().malware_scan_mode == "required"
    assert scan_upload(b"abc", Settings(malware_scan_mode="off")).status == "off"


# --------------------------------------------------------------------------
# O5-d signed URLs (local HMAC)
# --------------------------------------------------------------------------
def test_local_signed_url_downloads_without_credentials(client, project_id):
    payload = _wav_bytes()
    with settings_env(auth_mode="token", auth_token="signed-test-token",
                      signed_url_secret="unit-test-secret", signed_url_expiry_seconds="300"):
        upload = client.post(
            f"/api/v1/projects/{project_id}/assets",
            files={"file": ("narration.wav", io.BytesIO(payload), "audio/wav")},
            headers={"x-api-key": "signed-test-token"},
        )
        assert upload.status_code == 201, upload.text
        asset_id = upload.json()["id"]

        issued = client.post(f"/api/v1/assets/{asset_id}/signed-url",
                             headers={"x-api-key": "signed-test-token"})
        assert issued.status_code == 200, issued.text
        body = issued.json()
        assert body["backend"] == "local" and body["method"] == "GET"
        assert body["url"].startswith(f"/api/v1/assets/{asset_id}/download?expires=")

        # No Authorization header at all: the signature is the capability.
        downloaded = client.get(body["url"])
        assert downloaded.status_code == 200
        assert downloaded.content == payload


def test_local_signed_url_rejects_tampering_expiry_and_scope(client, project_id):
    with settings_env(auth_mode="token", auth_token="signed-test-token",
                      signed_url_secret="unit-test-secret", signed_url_expiry_seconds="300"):
        upload = client.post(
            f"/api/v1/projects/{project_id}/assets",
            files={"file": ("a.wav", io.BytesIO(_wav_bytes()), "audio/wav")},
            headers={"x-api-key": "signed-test-token"},
        ).json()
        other = client.post(
            f"/api/v1/projects/{project_id}/assets",
            files={"file": ("b.wav", io.BytesIO(_wav_bytes(b"\x11\x22" * 100)), "audio/wav")},
            headers={"x-api-key": "signed-test-token"},
        ).json()
        url = client.post(f"/api/v1/assets/{upload['id']}/signed-url",
                          headers={"x-api-key": "signed-test-token"}).json()["url"]
        query = dict(parse_qsl(urlsplit(url).query))
        expires, signature = query["expires"], query["signature"]

        tampered = client.get(url.replace(signature, "0" * 64))
        assert tampered.status_code == 403
        assert tampered.json()["error"]["details"]["reason"] == "signature does not match this asset"

        # A valid signature for asset A must not open asset B.
        cross = client.get(f"/api/v1/assets/{other['id']}/download?expires={expires}&signature={signature}")
        assert cross.status_code == 403

        # Expired capability: mint the signature directly for a past timestamp.
        past = int(time.time()) - 10
        from app.services.signed_urls import _sign_local
        expired_sig = _sign_local(upload["id"], past, "unit-test-secret")
        expired = client.get(
            f"/api/v1/assets/{upload['id']}/download?expires={past}&signature={expired_sig}"
        )
        assert expired.status_code == 403
        assert expired.json()["error"]["details"]["reason"] == "signature has expired"


def test_signed_url_expiry_is_bounded(client, project_id):
    with settings_env(auth_mode="token", auth_token="signed-test-token",
                      signed_url_secret="unit-test-secret"):
        upload = client.post(
            f"/api/v1/projects/{project_id}/assets",
            files={"file": ("c.wav", io.BytesIO(_wav_bytes()), "audio/wav")},
            headers={"x-api-key": "signed-test-token"},
        ).json()
        response = client.post(f"/api/v1/assets/{upload['id']}/signed-url",
                                json={"expires_seconds": 999999},
                                headers={"x-api-key": "signed-test-token"})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"


def test_signed_url_requires_configuration_or_credentials(client, project_id):
    with settings_env(auth_mode="token", auth_token="signed-test-token",
                      signed_url_secret=None):
        upload = client.post(
            f"/api/v1/projects/{project_id}/assets",
            files={"file": ("d.wav", io.BytesIO(_wav_bytes()), "audio/wav")},
            headers={"x-api-key": "signed-test-token"},
        ).json()
        assert client.get(f"/api/v1/assets/{upload['id']}/download").status_code == 401
        assert client.get(
            f"/api/v1/assets/{upload['id']}/download?expires=1&signature=abc"
        ).status_code == 403
        response = client.post(f"/api/v1/assets/{upload['id']}/signed-url",
                               headers={"x-api-key": "signed-test-token"})
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "signed_url_unavailable"


# --------------------------------------------------------------------------
# O5-d signed URLs (S3 presigned, real emulator + independent SigV4 check)
# --------------------------------------------------------------------------
def _wait_for_port(port: int, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return
        except OSError:
            time.sleep(0.2)
    raise AssertionError(f"port {port} never opened")


def _sigv4_presign_signature(url: str, secret: str, region: str, service: str = "s3") -> str:
    """Independent SigV4 recomputation (does not use botocore)."""
    parsed = urlsplit(url)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    params.pop("X-Amz-Signature")
    amz_date = params["X-Amz-Date"]
    credential = params["X-Amz-Credential"]
    signed_headers = params["X-Amz-SignedHeaders"]

    encoded = sorted(
        (quote(name, safe="-_.~"), quote(value, safe="-_.~"))
        for name, value in params.items()
    )
    canonical_query = "&".join(f"{name}={value}" for name, value in encoded)
    canonical_request = "\n".join([
        "GET", parsed.path or "/", canonical_query,
        f"host:{parsed.netloc}\n", signed_headers, "UNSIGNED-PAYLOAD",
    ])
    scope = "/".join(credential.split("/")[1:])
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256", amz_date, scope,
        hashlib.sha256(canonical_request.encode()).hexdigest(),
    ])

    def sign(key: bytes, message: str) -> bytes:
        return hmac.new(key, message.encode(), hashlib.sha256).digest()

    key = sign(("AWS4" + secret).encode(), amz_date[:8])
    for part in (region, service, "aws4_request"):
        key = sign(key, part)
    return hmac.new(key, string_to_sign.encode(), hashlib.sha256).hexdigest()


@pytest.fixture()
def moto_s3():
    port = _free_port()
    process = subprocess.Popen(
        [sys.executable, "-m", "moto.server", "-H", "127.0.0.1", "-p", str(port)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        _wait_for_port(port)
        endpoint = f"http://127.0.0.1:{port}"
        import boto3

        boto3.client("s3", endpoint_url=endpoint, aws_access_key_id="testing",
                     aws_secret_access_key="testing", region_name="us-east-1"
                     ).create_bucket(Bucket="media-forge-test")
        yield endpoint
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


def test_s3_presigned_url_is_sigv4_and_downloads(client, project_id, moto_s3):
    with settings_env(storage_backend="s3", s3_endpoint_url=moto_s3,
                      s3_bucket="media-forge-test", s3_access_key="testing",
                      s3_secret_key="testing", s3_region="us-east-1",
                      s3_signed_url_expiry_seconds="300"):
        upload = client.post(
            f"/api/v1/projects/{project_id}/assets",
            files={"file": ("s3.wav", io.BytesIO(_wav_bytes(b"\x33\x44" * 128)), "audio/wav")},
        )
        assert upload.status_code == 201, upload.text
        asset = upload.json()
        asset_id = asset["id"]

        issued = client.post(f"/api/v1/assets/{asset_id}/signed-url")
        assert issued.status_code == 200, issued.text
        url = issued.json()["url"]
        assert issued.json()["backend"] == "s3"
        assert url.startswith(moto_s3)

        # Independent verification of the signature (not a botocore echo).
        expected = _sigv4_presign_signature(url, "testing", "us-east-1")
        assert dict(parse_qsl(urlsplit(url).query))["X-Amz-Signature"] == expected

        # The URL is a working capability against the emulator.
        response = httpx.get(url)
        assert response.status_code == 200, response.text
        assert response.content[:4] == b"RIFF"

        # And the same object is readable through the storage contract.
        settings = get_settings()
        storage = S3Storage(settings)
        digest = asset["checksum_sha256"]
        key = f"assets/{digest[:2]}/{digest}.wav"
        assert storage.open(key)[:4] == b"RIFF"


def test_s3_presign_rejects_out_of_range_expiry():
    with settings_env(storage_backend="s3", s3_bucket="b", s3_access_key="k",
                      s3_secret_key="s"):
        settings = get_settings()
        storage = S3Storage(settings)
        for seconds in (0, 60 * 60 * 24 * 8):
            with pytest.raises(StorageError):
                storage.presign_get("assets/ab/abc.wav", seconds)

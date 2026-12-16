from __future__ import annotations

import json
import time
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.auth import RateLimiter, SupabaseAdmin
from app.config import Settings
from app.errors import ApiError
from app.main import create_app
from tests.conftest import cxr_like, encode

USER = "11111111-1111-1111-1111-111111111111"
EC_KEY = ec.generate_private_key(ec.SECP256R1())
HS_SECRET = "test-secret-that-is-at-least-32-bytes-long"


def token(alg: str = "ES256", **claims: Any) -> str:
    payload = {"sub": USER, "aud": "authenticated", "exp": int(time.time()) + 600, **claims}
    key: Any = EC_KEY if alg == "ES256" else HS_SECRET
    return jwt.encode(payload, key, algorithm=alg)


class FakeJwks:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def get_signing_key_from_jwt(self, _token: str) -> Any:
        if self.fail:
            raise jwt.PyJWKClientConnectionError("unreachable")
        return type("Key", (), {"key": EC_KEY.public_key()})()


class FakeSupabase:
    """Records REST calls made through SupabaseAdmin by swapping its httpx transport."""

    def __init__(self, status: str = "verified") -> None:
        self.status = status
        self.audits: list[dict[str, Any]] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            rows = [{"verification_status": self.status}] if self.status else []
            return httpx.Response(200, json=rows)
        self.audits.append(json.loads(req.content))
        return httpx.Response(201)


@pytest.fixture
def auth_client(predictor):
    def _make(status: str = "verified", jwks_fail: bool = False, **overrides: Any):
        settings = Settings(
            _env_file=None,
            supabase_url="http://supabase.test",
            supabase_service_role_key="service-role",
            **overrides,
        )
        fake = FakeSupabase(status)
        client = TestClient(create_app(settings, predictor=predictor))
        client.__enter__()  # run lifespan, which builds app.state.auth
        auth = client.app.state.auth
        auth.verifier.jwks = FakeJwks(fail=jwks_fail)
        auth.supabase = SupabaseAdmin(
            settings,
            http=httpx.Client(
                base_url="http://supabase.test/rest/v1", transport=httpx.MockTransport(fake.handler)
            ),
        )
        return client, fake

    return _make


def post(client, bearer: str | None):
    headers = {"Authorization": f"Bearer {bearer}"} if bearer else {}
    return client.post(
        "/api/v1/ground",
        files={"image": ("x.png", encode(cxr_like(), ".png"))},
        data={"prompt": "efusi pleura"},
        headers=headers,
    )


def assert_code(resp, status: int, code: str) -> None:
    assert resp.status_code == status, resp.text
    assert resp.json()["error_code"] == code


def test_missing_token_401(auth_client):
    client, _ = auth_client()
    assert_code(post(client, None), 401, "UNAUTHORIZED")


def test_valid_es256_token_ok_and_audited(auth_client):
    client, fake = auth_client()
    assert post(client, token()).status_code == 200
    client.app.state.auth.supabase._pool.shutdown(wait=True)
    assert fake.audits == [
        {
            "doctor_id": USER,
            "http_status": 200,
            "latency_ms": fake.audits[0]["latency_ms"],
            "model_version": "thoraxground-dn121-dbiobert-v1.0",
            "input_format": "png",
            "finding_detected": True,
        }
    ]  # metadata only: no prompt, image or bbox


def test_expired_token_401(auth_client):
    client, _ = auth_client()
    assert_code(post(client, token(exp=int(time.time()) - 10)), 401, "UNAUTHORIZED")


def test_wrong_audience_401(auth_client):
    client, _ = auth_client()
    assert_code(post(client, token(aud="anon")), 401, "UNAUTHORIZED")


def test_tampered_token_401(auth_client):
    client, _ = auth_client()
    other = jwt.encode(
        {"sub": USER, "aud": "authenticated", "exp": int(time.time()) + 60},
        ec.generate_private_key(ec.SECP256R1()),
        algorithm="ES256",
    )
    assert_code(post(client, other), 401, "UNAUTHORIZED")


def test_hs256_only_when_secret_set(auth_client):
    client, _ = auth_client()
    assert_code(post(client, token("HS256")), 401, "UNAUTHORIZED")
    client, _ = auth_client(supabase_jwt_secret=HS_SECRET)
    assert post(client, token("HS256")).status_code == 200


def test_jwks_unreachable_401_not_500(auth_client):
    client, _ = auth_client(jwks_fail=True)
    assert_code(post(client, token()), 401, "UNAUTHORIZED")


@pytest.mark.parametrize("status", ["pending", "rejected", ""])
def test_unverified_doctor_403(auth_client, status):
    client, fake = auth_client(status=status)
    assert_code(post(client, token()), 403, "UNVERIFIED_DOCTOR")
    assert fake.audits == []  # requests rejected before auth succeeds are not audited


def test_error_after_auth_is_audited_without_payload(auth_client):
    client, fake = auth_client()
    resp = client.post(
        "/api/v1/ground",
        files={"image": ("x.gif", b"GIF89a....")},
        data={"prompt": "efusi pleura"},
        headers={"Authorization": f"Bearer {token()}"},
    )
    assert_code(resp, 415, "UNSUPPORTED_MEDIA")
    client.app.state.auth.supabase._pool.shutdown(wait=True)
    assert fake.audits[0]["http_status"] == 415 and fake.audits[0]["input_format"] is None


def test_rate_limit_sliding_window():
    now = [0.0]
    limiter = RateLimiter(20, clock=lambda: now[0])
    for _ in range(20):
        limiter.hit("a")
    with pytest.raises(ApiError) as exc:
        limiter.hit("a")
    assert exc.value.status == 429 and exc.value.error_code == "RATE_LIMITED"
    limiter.hit("b")  # other doctors are unaffected
    now[0] = 61.0
    limiter.hit("a")


def test_missing_supabase_settings_fail_fast(predictor):
    with pytest.raises(RuntimeError), TestClient(create_app(Settings(_env_file=None), predictor=predictor)):
        pass

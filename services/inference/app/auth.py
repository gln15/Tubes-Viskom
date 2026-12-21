"""Supabase JWT auth, verified-doctor check, rate limit, audit log and analysis history (PRD v1.2)."""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import cv2
import httpx
import jwt
import numpy as np
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings
from app.errors import ApiError

logger = logging.getLogger("thoraxground")

DEV_USER_ID = "00000000-0000-0000-0000-000000000000"
VERIFIED_CACHE_S = 60.0
HISTORY_BUCKET = "cxr-images"
CLEANUP_EVERY_S = 3600.0
ASYMMETRIC_ALGS = ("ES256", "RS256")


def _unauthorized() -> ApiError:
    return ApiError(401, "UNAUTHORIZED", "Sesi tidak valid atau kedaluwarsa. Silakan masuk kembali.")


class JwtVerifier:
    """Verifies Supabase access tokens: JWKS for ES256/RS256, the legacy secret for HS256 if configured."""

    def __init__(self, settings: Settings) -> None:
        self._secret = settings.supabase_jwt_secret or None
        self.jwks: Any = jwt.PyJWKClient(
            f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json",
            cache_keys=True,
            lifespan=600,
            timeout=5,
        )

    def verify(self, token: str) -> str:
        """Return the user id (`sub`) or raise 401."""
        try:
            alg = jwt.get_unverified_header(token).get("alg")
            if alg == "HS256" and self._secret:
                key: Any = self._secret
            elif alg in ASYMMETRIC_ALGS:
                key = self.jwks.get_signing_key_from_jwt(token).key
            else:
                raise _unauthorized()
            claims = jwt.decode(
                token, key, algorithms=[alg], audience="authenticated", options={"require": ["exp", "sub"]}
            )
        except jwt.PyJWTError as exc:  # includes expired, bad audience and JWKS unreachable
            raise _unauthorized() from exc
        return str(claims["sub"])


class SupabaseAdmin:
    """Server-side Supabase REST calls with the service role key (never sent to the browser)."""

    def __init__(self, settings: Settings, http: httpx.Client | None = None) -> None:
        key = settings.supabase_service_role_key
        self._http = http or httpx.Client(
            base_url=f"{settings.supabase_url.rstrip('/')}/rest/v1",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            timeout=15.0,
        )
        self._storage = f"{settings.supabase_url.rstrip('/')}/storage/v1"
        self._retention_days = settings.retention_days
        self._next_cleanup = 0.0
        self._verified_until: dict[str, float] = {}
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="audit")

    def is_verified(self, user_id: str) -> bool:
        if self._verified_until.get(user_id, 0.0) > time.monotonic():
            return True
        resp = self._http.get(
            "/doctor_profiles", params={"user_id": f"eq.{user_id}", "select": "verification_status"}
        )
        resp.raise_for_status()
        verified = any(row.get("verification_status") == "verified" for row in resp.json())
        if verified:  # only cache positives so a rejection takes effect immediately
            self._verified_until[user_id] = time.monotonic() + VERIFIED_CACHE_S
        return verified

    def audit(self, row: dict[str, Any]) -> None:
        """Insert one inference_audit_logs row in the background; failures never affect the response."""
        self._pool.submit(self._insert_audit, row)

    def _insert_audit(self, row: dict[str, Any]) -> None:
        try:
            self._http.post(
                "/inference_audit_logs", json=row, headers={"Prefer": "return=minimal"}
            ).raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("audit_failed type=%s", type(exc).__name__)

    def save_analysis(self, record_id: str, gray: np.ndarray, row: dict[str, Any]) -> None:
        """Store the image (8-bit grayscale PNG: no DICOM tags, no EXIF) and its analysis row, in the
        background; failures are logged without content and never affect the response."""
        self._pool.submit(self._save_analysis, record_id, gray, row)

    def _save_analysis(self, record_id: str, gray: np.ndarray, row: dict[str, Any]) -> None:
        path = f"{row['doctor_id']}/{record_id}.png"
        try:
            ok, png = cv2.imencode(".png", gray)
            if not ok:
                raise RuntimeError("png encode failed")
            self._http.post(
                f"{self._storage}/object/{HISTORY_BUCKET}/{path}",
                content=png.tobytes(),
                headers={"Content-Type": "image/png"},
            ).raise_for_status()
            self._http.post(
                "/analysis_records",
                json={**row, "record_id": record_id, "image_path": path},
                headers={"Prefer": "return=minimal"},
            ).raise_for_status()
        except (httpx.HTTPError, RuntimeError) as exc:
            logger.warning("history_save_failed type=%s", type(exc).__name__)
        self._cleanup_if_due()

    def _cleanup_if_due(self) -> None:
        """Delete records and images older than RETENTION_DAYS, at most once an hour (runs in the pool).

        shortcut: deletes up to 200 records per run; enough for a prototype, use a scheduled job at scale.
        """
        if self._retention_days <= 0 or time.monotonic() < self._next_cleanup:
            return
        self._next_cleanup = time.monotonic() + CLEANUP_EVERY_S
        cutoff = (datetime.now(UTC) - timedelta(days=self._retention_days)).isoformat()
        try:
            old = self._http.get(
                "/analysis_records",
                params={"created_at": f"lt.{cutoff}", "select": "record_id,image_path", "limit": "200"},
            )
            old.raise_for_status()
            rows = old.json()
            if not rows:
                return
            self._http.request(
                "DELETE",
                f"{self._storage}/object/{HISTORY_BUCKET}",
                json={"prefixes": [r["image_path"] for r in rows]},
            ).raise_for_status()
            ids = ",".join(r["record_id"] for r in rows)
            self._http.delete("/analysis_records", params={"record_id": f"in.({ids})"}).raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("history_cleanup_failed type=%s", type(exc).__name__)


class RateLimiter:
    """Sliding window per key.

    shortcut: in-memory, so the limit is per instance; move to Redis/Postgres if Cloud Run scales past one
    instance and the limit must be global.
    """

    def __init__(
        self, limit: int, window_s: float = 60.0, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._limit, self._window, self._clock = limit, window_s, clock
        self._hits: defaultdict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> None:
        now = self._clock()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - self._window:
                hits.popleft()
            if len(hits) >= self._limit:
                raise ApiError(
                    429, "RATE_LIMITED", "Terlalu banyak permintaan. Tunggu sebentar lalu coba lagi."
                )
            hits.append(now)


class Auth:
    def __init__(self, settings: Settings) -> None:
        self.disabled = settings.auth_disabled
        self.limiter = RateLimiter(settings.rate_limit_per_minute)
        self.verifier: JwtVerifier | None = None
        self.supabase: SupabaseAdmin | None = None
        if self.disabled:
            logger.warning("auth_disabled: every request is accepted as a dev user; never use in deployment")
            return
        if not (settings.supabase_url and settings.supabase_service_role_key):
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required (or AUTH_DISABLED=true)."
            )
        self.verifier = JwtVerifier(settings)
        self.supabase = SupabaseAdmin(settings)


bearer = HTTPBearer(auto_error=False, description="Supabase access token (JWT)")


def require_verified_doctor(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> str:
    """Return the doctor's user id: 401 without a valid token, 403 if not verified, 429 above the limit."""
    auth: Auth = request.app.state.auth
    if auth.disabled:
        user_id = DEV_USER_ID
    else:
        if credentials is None or auth.verifier is None or auth.supabase is None:
            raise _unauthorized()
        user_id = auth.verifier.verify(credentials.credentials)
        if not auth.supabase.is_verified(user_id):
            raise ApiError(403, "UNVERIFIED_DOCTOR", "Akun Anda belum terverifikasi STR.")
    auth.limiter.hit(user_id)
    return user_id

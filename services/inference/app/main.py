"""ThoraxGround inference API (FastAPI)."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Any

import numpy as np
import torch
from fastapi import Depends, FastAPI, File, Form, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from starlette.formparsers import MultiPartParser

from app.auth import Auth, require_verified_doctor
from app.config import FALLBACK_THRESHOLD, Settings, get_settings
from app.errors import ApiError, error_response, install_error_handlers
from app.grounding import Predictor, Store, ground, screen, to_png
from app.schemas import ErrorResponse, GroundResponse, HealthResponse, ScreenResponse

logger = logging.getLogger("thoraxground")
logging.basicConfig(level=logging.INFO, format="%(message)s")
# uvicorn's access log prints the full path and query; only our middleware logs requests.
logging.getLogger("uvicorn.access").disabled = True

MULTIPART_OVERHEAD_BYTES = 64 * 1024
ERROR_RESPONSES = {code: {"model": ErrorResponse} for code in (400, 401, 403, 413, 415, 422, 429, 500)}


def create_app(settings: Settings | None = None, predictor: Predictor | None = None) -> FastAPI:
    settings = settings or get_settings()
    max_body = max(settings.max_image_bytes, settings.max_dicom_bytes) + MULTIPART_OVERHEAD_BYTES
    # Starlette spools uploads above 1 MB to a temp file on disk; keep them in memory (zero-retention).
    MultiPartParser.spool_max_size = max_body

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.auth = Auth(settings)  # fails fast when Supabase settings are missing
        if predictor is None:
            from thoraxground.inference import ThoraxGroundPredictor

            # translation_cache_size=0: prompts must not outlive their request.
            app.state.predictor = ThoraxGroundPredictor(
                settings.ckpt_path, device=settings.device, translation_cache_size=0
            )
        else:
            app.state.predictor = predictor
        # One threshold for every endpoint and for the web slider's starting point.
        app.state.default_threshold = (
            settings.default_threshold
            if settings.default_threshold is not None
            else app.state.predictor.calibrated_conf_threshold or FALLBACK_THRESHOLD
        )
        yield

    app = FastAPI(title="ThoraxGround Inference API", version="1.0.0", lifespan=lifespan)
    app.state.settings = settings
    install_error_handlers(app)

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        t0 = time.perf_counter()
        request.state.request_id = str(uuid.uuid4())
        length = request.headers.get("content-length")
        if request.method == "POST" and length is not None and int(length) > max_body:
            response: Response = error_response(
                request, 413, "PAYLOAD_TOO_LARGE", "Ukuran file melebihi batas yang diizinkan."
            )
        else:
            try:
                response = await call_next(request)
            except Exception as exc:  # also logged and given a request_id, without the message
                logger.error("unhandled_error type=%s", type(exc).__name__)
                response = error_response(
                    request, 500, "INFERENCE_ERROR", "Terjadi kesalahan saat inferensi. Coba lagi."
                )
        response.headers["X-Request-ID"] = request.state.request_id
        # Only these four keys are ever logged: no body, query, or prompt.
        logger.info(
            json.dumps(
                {
                    "request_id": request.state.request_id,
                    "path": request.url.path,
                    "status": response.status_code,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
            )
        )
        return response

    # Added last so it is the outermost layer: error responses (413, 500) also get CORS headers.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["X-Request-ID"],
    )

    @app.get("/health", response_model=HealthResponse)
    def health(request: Request) -> HealthResponse:
        return HealthResponse(
            status="ok",
            cuda_available=torch.cuda.is_available(),
            model_version=settings.model_version,
            warm=getattr(request.app.state, "predictor", None) is not None,
        )

    upload_limit = max(settings.max_image_bytes, settings.max_dicom_bytes)

    def read_upload(image: UploadFile) -> bytes:
        try:
            data = image.file.read(upload_limit + 1)
        finally:
            image.file.close()
        if len(data) > upload_limit:
            raise ApiError(413, "PAYLOAD_TOO_LARGE", "Ukuran file melebihi batas yang diizinkan.")
        return data

    def audit(
        request: Request,
        doctor_id: str,
        t0: float,
        http_status: int,
        input_format: str | None,
        finding_detected: bool | None,
    ) -> None:
        supabase = request.app.state.auth.supabase
        if supabase is not None:
            # FR-SEC-04: technical metadata only, never the prompt, image or prediction.
            supabase.audit(
                {
                    "doctor_id": doctor_id,
                    "http_status": http_status,
                    "latency_ms": round((time.perf_counter() - t0) * 1000),
                    "model_version": settings.model_version,
                    "input_format": input_format,
                    "finding_detected": finding_detected,
                }
            )

    def history_store(request: Request, doctor_id: str) -> Store | None:
        supabase = request.app.state.auth.supabase
        if supabase is None or not settings.store_history:
            return None

        def store(gray: np.ndarray, row: dict[str, Any]) -> str:
            record_id = str(uuid.uuid4())
            supabase.save_analysis(record_id, gray, {**row, "doctor_id": doctor_id})
            return record_id

        return store

    @app.post("/api/v1/ground", response_model=GroundResponse, responses=ERROR_RESPONSES)
    def ground_endpoint(
        request: Request,
        doctor_id: Annotated[str, Depends(require_verified_doctor)],
        image: Annotated[UploadFile, File(description="CXR: JPG/PNG ≤ 10 MB atau DICOM ≤ 25 MB")],
        prompt: Annotated[str, Form(description="Kueri Bahasa Indonesia, 3–200 karakter")],
        confidence_threshold: Annotated[float | None, Form(ge=0.0, le=1.0)] = None,
        return_image: Annotated[bool, Form()] = False,
        return_attention: Annotated[bool, Form()] = True,
    ) -> GroundResponse:
        t0 = time.perf_counter()
        http_status = 500
        result: GroundResponse | None = None
        try:
            result = ground(
                request.app.state.predictor,
                settings,
                read_upload(image),
                prompt,
                request.app.state.default_threshold if confidence_threshold is None else confidence_threshold,
                return_image,
                return_attention,
                request.state.request_id,
                history_store(request, doctor_id),
            )
            http_status = 200
            return result
        except ApiError as exc:
            http_status = exc.status
            raise
        finally:
            audit(
                request,
                doctor_id,
                t0,
                http_status,
                result.input_format if result else None,
                result.finding_detected if result else None,
            )

    @app.post("/api/v1/screen", response_model=ScreenResponse, responses=ERROR_RESPONSES)
    def screen_endpoint(
        request: Request,
        doctor_id: Annotated[str, Depends(require_verified_doctor)],
        image: Annotated[UploadFile, File(description="CXR: JPG/PNG ≤ 10 MB atau DICOM ≤ 25 MB")],
        confidence_threshold: Annotated[float | None, Form(ge=0.0, le=1.0)] = None,
    ) -> ScreenResponse:
        """Skrining: grounding ke-14 kelas temuan sekaligus pada satu citra."""
        t0 = time.perf_counter()
        http_status = 500
        result: ScreenResponse | None = None
        try:
            result = screen(
                request.app.state.predictor,
                settings,
                read_upload(image),
                request.app.state.default_threshold if confidence_threshold is None else confidence_threshold,
                request.state.request_id,
                history_store(request, doctor_id),
            )
            http_status = 200
            return result
        except ApiError as exc:
            http_status = exc.status
            raise
        finally:
            audit(
                request,
                doctor_id,
                t0,
                http_status,
                result.input_format if result else None,
                any(f.finding_detected for f in result.findings) if result else None,
            )

    @app.post(
        "/api/v1/preprocess",
        response_class=Response,
        responses={200: {"content": {"image/png": {}}, "description": "PNG grayscale 8-bit"}}
        | ERROR_RESPONSES,
    )
    def preprocess_endpoint(
        _doctor_id: Annotated[str, Depends(require_verified_doctor)],
        image: Annotated[UploadFile, File(description="CXR: DICOM ≤ 25 MB (atau JPG/PNG ≤ 10 MB)")],
    ) -> Response:
        """Konversi DICOM (windowing) ke PNG lossless di memori; dipakai klien untuk pratinjau dan
        permintaan berikutnya agar tidak mengunggah ulang DICOM besar."""
        return Response(content=to_png(settings, read_upload(image)), media_type="image/png")

    return app


app = create_app()

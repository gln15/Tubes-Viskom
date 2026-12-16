"""ThoraxGround inference API (FastAPI)."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated

import torch
from fastapi import Depends, FastAPI, File, Form, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from starlette.formparsers import MultiPartParser

from app.auth import Auth, require_verified_doctor
from app.config import Settings, get_settings
from app.errors import ApiError, error_response, install_error_handlers
from app.grounding import Predictor, ground
from app.schemas import ErrorResponse, GroundResponse, HealthResponse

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
        limit = max(settings.max_image_bytes, settings.max_dicom_bytes)
        try:
            try:
                data = image.file.read(limit + 1)
            finally:
                image.file.close()
            if len(data) > limit:
                raise ApiError(413, "PAYLOAD_TOO_LARGE", "Ukuran file melebihi batas yang diizinkan.")
            result = ground(
                request.app.state.predictor,
                settings,
                data,
                prompt,
                confidence_threshold,
                return_image,
                return_attention,
                request.state.request_id,
            )
            http_status = 200
            return result
        except ApiError as exc:
            http_status = exc.status
            raise
        finally:
            supabase = request.app.state.auth.supabase
            if supabase is not None:
                # FR-SEC-04: technical metadata only, never the prompt, image or prediction.
                supabase.audit(
                    {
                        "doctor_id": doctor_id,
                        "http_status": http_status,
                        "latency_ms": round((time.perf_counter() - t0) * 1000),
                        "model_version": settings.model_version,
                        "input_format": result.input_format if result else None,
                        "finding_detected": result.finding_detected if result else None,
                    }
                )

    return app


app = create_app()

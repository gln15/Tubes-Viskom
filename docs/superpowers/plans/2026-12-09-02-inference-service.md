# Plan 02 — Inference Service (FastAPI) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Layanan FastAPI `POST /api/v1/ground` + `GET /health` yang memverifikasi JWT Supabase, memvalidasi unggahan di memori, menjalankan translasi + model grounding, dan mengembalikan JSON sesuai PRD §8.5 tanpa menyimpan citra/kueri apa pun.

**Architecture:** `api/` (router tipis) → `services/grounding_service.py` (orkestrasi + `try/finally`) → `inference/` (validasi unggahan, engine) → paket `thoraxground`. Engine di balik `Protocol`; `ENGINE=mock` mengembalikan bbox deterministik sehingga kontrak bisa dikunci dan web dibangun sebelum checkpoint ada.

**Tech Stack:** Python 3.11, FastAPI, Pydantic v2, pydantic-settings, Uvicorn, PyJWT[crypto], httpx, Pillow, `thoraxground` (instalasi inti dari `ml/`); tes: pytest, respx.

**Spec:** `PRD.md` §5.4 (FR-AUTH-04, FR-AI-*, FR-SEC-*), §8.5, §8.6, §8.7; `AGENTS.md` §5–6. Skill: `fastapi`.

## Global Constraints

- Zero-retention: unggahan hanya `bytes` → `np.ndarray`; tidak ada `tempfile`, `UploadFile` ke disk, atau log body/kueri/base64. Batas ukuran dicek **sebelum** decode.
- Log hanya `request_id, path, status, latency_ms`.
- Error seragam: `{"status": "error", "error_code", "message" (Bahasa Indonesia), "request_id"}`; kode & status persis tabel PRD §8.6.
- Batas: JPG/PNG ≤ 10 MB (`MAX_IMAGE_BYTES = 10 * 1024 * 1024`); prompt 3–200 karakter setelah `strip()`; rate limit 20 req/menit per `doctor_id`.
- CORS: hanya `CORS_ORIGINS` (default `http://localhost:3000`).
- JWT: JWKS `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` (ES256/RS256), fallback HS256 `SUPABASE_JWT_SECRET` bila diset; `aud = "authenticated"`.
- Model dimuat sekali di lifespan; `torch.inference_mode()`; `torch.cuda.empty_cache()` hanya bila CUDA.
- CXR guard: rasio aspek w/h ∈ [0.6, 1.6], sisi terpendek ≥ 256 px, mayoritas piksel grayscale.
- Mengubah kontrak = perbarui `docs/api/openapi.json` + tipe frontend + tes dalam commit yang sama.

## Review Focus

1. **JPEG dengan EXIF orientation** (foto dari ponsel) → server menerapkan `ImageOps.exif_transpose` agar bbox cocok dengan citra yang ditampilkan browser (browser menghormati EXIF) (T2).
2. **PNG 16-bit / RGBA / palette, JPEG CMYK** → didekode menjadi grayscale uint8 tanpa error 500 (T2).
3. **Decompression bomb** (PNG kecil, dimensi 20000×20000) → 413 `PAYLOAD_TOO_LARGE` sebelum alokasi penuh (`Image.MAX_IMAGE_PIXELS = 40_000_000`, cek `img.size` sebelum `load()`) (T2).
4. **JWKS tidak terjangkau / token kedaluwarsa** → 401 `UNAUTHORIZED`, bukan 500; JWKS di-cache (T3).
5. **Prompt hanya spasi / emoji / 200 karakter multibyte** → panjang dihitung dalam karakter setelah `strip()`; spasi saja → 400 `INVALID_PROMPT` (T5).

---

### Task 1: Kerangka aplikasi — settings, error, logging, health, CORS

**Files:**
- Create: `services/inference/pyproject.toml` (atau `requirements.txt` ter-pin), `services/inference/app/{__init__,main}.py`, `app/core/{config,errors,logging}.py`, `app/api/{__init__,health}.py`, `app/schemas.py`, `services/inference/tests/{conftest,test_health,test_errors,test_logging}.py`, `services/inference/.env.example`

**Interfaces:**
- Produces:
  - `Settings(BaseSettings)`: `supabase_url: str`, `supabase_service_role_key: SecretStr`, `supabase_jwt_secret: SecretStr | None = None`, `cors_origins: list[str] = ["http://localhost:3000"]`, `engine: Literal["mock","torch"] = "mock"`, `model_dir: Path = Path("model_artifacts")`, `glossary_path: Path`, `max_image_bytes: int = 10_485_760`, `rate_limit_per_min: int = 20`, `audit_enabled: bool = True`; `get_settings()` (lru_cache).
  - `class ApiError(Exception): __init__(status: int, error_code: str, message: str)`; `install_error_handlers(app)` — juga memetakan `RequestValidationError` → 422 `UNPROCESSABLE_ENTITY` dan exception lain → 500 `INFERENCE_ERROR` (tanpa detail).
  - `RequestContextMiddleware`: set `request.state.request_id = uuid4()`, header `X-Request-ID`, satu baris log JSON `{request_id, path, status, latency_ms}`.
  - `ErrorResponse`, `HealthResponse(status: Literal["ok"], cuda_available: bool, model_version: str, warm: bool)` di `schemas.py`.
  - `create_app(settings: Settings | None = None) -> FastAPI` dengan lifespan yang memuat engine ke `app.state.engine` (Task 4 mengisi; untuk sekarang `None`).

- [ ] **Step 1: Tes gagal:**
  - `test_health_ok` → 200, kunci `status, cuda_available, model_version, warm`.
  - `test_unknown_exception_returns_uniform_500` — route uji yang raise `RuntimeError("secret detail")` → body `error_code == "INFERENCE_ERROR"`, `"secret detail" not in response.text`, ada `request_id`.
  - `test_log_line_has_only_allowed_keys` (`caplog`) — POST ke route uji dengan body `"rahasia pasien"` → satu log record, kuncinya tepat `{request_id, path, status, latency_ms}`, dan `"rahasia" not in caplog.text`.
  - `test_cors_rejects_unknown_origin` — preflight dari `https://evil.example` → tanpa header `access-control-allow-origin`.
- [ ] **Step 2:** `cd services/inference; pytest -q` → FAIL.
- [ ] **Step 3:** Implementasi. Matikan `uvicorn.access` log default (mencetak path+query) di `main.py`; hanya logger middleware yang aktif.
- [ ] **Step 4:** `pytest -q` → PASS; `ruff check . && ruff format --check .` bersih.
- [ ] **Step 5:** `git commit -m "feat(api): scaffold FastAPI app with uniform errors and safe logging"`

### Task 2: Validasi & decode unggahan in-memory + CXR guard

**Files:**
- Create: `app/inference/upload.py`, `tests/test_upload.py`, `tests/fixtures/` dibuat runtime via Pillow di `conftest.py` (tidak ada citra pasien di repo)

**Interfaces:**
- Consumes: `thoraxground.preprocess.to_grayscale_uint8`.
- Produces:
  - `ImageFormat = Literal["png", "jpeg"]`
  - `sniff_format(data: bytes) -> ImageFormat | None` (PNG `\x89PNG\r\n\x1a\n`; JPEG `\xff\xd8\xff`)
  - `@dataclass DecodedImage(gray: np.ndarray, width: int, height: int, fmt: ImageFormat)`
  - `decode_upload(data: bytes, max_bytes: int) -> DecodedImage` — raise `ApiError` 413 `PAYLOAD_TOO_LARGE` (ukuran / piksel > 40 MP), 415 `UNSUPPORTED_MEDIA` (magic bytes salah / korup / truncated)
  - `check_chest_xray(rgb: np.ndarray) -> None` — raise 422 `NOT_CHEST_XRAY`. Grayscale: ≥ 90% piksel dengan `max(R,G,B) - min(R,G,B) ≤ 12`.

- [ ] **Step 1: Tes gagal:** `test_png_disguised_as_jpg_detected_by_magic`, `test_text_file_named_png_415`, `test_truncated_png_415`, `test_oversize_413_before_decode` (patch `Image.open` → assert tidak dipanggil), `test_pixel_bomb_413`, `test_exif_rotated_jpeg_dimensions` (JPEG 300×500 dengan orientasi 6 → `width=500, height=300`), `test_16bit_png_and_rgba_decode`, `test_colorful_photo_rejected_422`, `test_aspect_2_to_1_rejected`, `test_small_200px_rejected`, `test_synthetic_cxr_like_passes` (gradien grayscale 1024×1024).
- [ ] **Step 2–4:** FAIL → implementasi (semua via `io.BytesIO`) → PASS.
- [ ] **Step 5:** `git commit -m "feat(api): add in-memory upload validation and CXR sanity guard"`

### Task 3: Auth JWT + dokter terverifikasi + rate limit

**Files:**
- Create: `app/core/auth.py`, `app/core/ratelimit.py`, `tests/test_auth.py`, `tests/test_ratelimit.py`

**Interfaces:**
- Produces:
  - `@dataclass Principal(user_id: UUID)`
  - `class JwtVerifier: __init__(settings)`; `verify(token: str) -> Principal` (PyJWT `PyJWKClient(cache_keys=True, lifespan=600)`; header `alg` HS256 → secret fallback bila ada, selain itu tolak)
  - `class DoctorStatusClient: async is_verified(user_id: UUID) -> bool` — `GET {SUPABASE_URL}/rest/v1/doctor_profiles?user_id=eq.<id>&select=verification_status` dengan service role; cache TTL 60 s.
  - Dependency `require_verified_doctor(request) -> Principal`: tanpa/invalid Bearer → 401 `UNAUTHORIZED`; tidak verified → 403 `UNVERIFIED_DOCTOR`; lalu `RateLimiter.hit(user_id)` → 429 `RATE_LIMITED`.
  - `class RateLimiter(limit: int, window_s: float = 60.0, clock=time.monotonic)`; `hit(key: str) -> None` (sliding window in-memory; cukup karena concurrency per instans; dicatat sebagai keterbatasan multi-instans).

- [ ] **Step 1: Tes gagal** (kunci EC dibuat di tes, JWKS di-mock dengan `respx`): `test_missing_token_401`, `test_expired_token_401`, `test_wrong_audience_401`, `test_valid_es256_token_ok`, `test_hs256_fallback_only_when_secret_set`, `test_jwks_unreachable_401_not_500`, `test_unverified_doctor_403`, `test_rate_limit_21st_request_429` (clock palsu; request ke-21 dalam 60 s → 429, setelah 61 s → OK).
- [ ] **Step 2–4:** FAIL → implementasi → PASS.
- [ ] **Step 5:** `git commit -m "feat(api): verify Supabase JWT via JWKS and enforce verified doctors"`

### Task 4: Engine (mock & torch)

**Files:**
- Create: `app/inference/engine.py`, `tests/test_engine.py`

**Interfaces:**
- Consumes: `thoraxground.bbox.letterbox`, `boxes_lb_to_orig`, `norm_to_pixels`; `thoraxground.preprocess.to_model_input`; `thoraxground.model.ThoraxGroundModel`, `GroundingConfig`; `thoraxground.translate.Translator`, `TranslationResult` (Plan 01 T1, T2, T6, T11).
- Produces:
  - `@dataclass Prediction(bbox_normalized: tuple[float,float,float,float], confidence: float, attention: list[list[float]] | None)`
  - `class Engine(Protocol): model_version: str; default_threshold: float; warm: bool; translate(prompt_id: str) -> TranslationResult; predict(gray: np.ndarray, prompt_en: str) -> Prediction`
  - `MockEngine` — `model_version = "mock-0"`, `default_threshold = 0.30`; bbox `[0.2, 0.3, 0.5, 0.7]`, confidence `0.85`, kecuali prompt EN mengandung `"pneumothorax"` → confidence `0.10` (agar UI status "tidak ditemukan" bisa diuji); translator = glosarium pre-mapping saja (tanpa MT).
  - `TorchEngine.load(model_dir: Path, glossary_path: Path) -> TorchEngine` — baca `model_config.json` + `model.pt`; device CUDA bila ada; warm-up satu forward dummy lalu `warm = True`.
  - `load_engine(settings) -> Engine`.

- [ ] **Step 1: Tes gagal:** `test_mock_engine_contract`, `test_mock_pneumothorax_low_confidence`, `test_torch_engine_maps_bbox_to_original` (model kecil `weights=None` disimpan ke `tmp_path`; citra 600×1000 → bbox_normalized ∈ [0,1], dan hasil sama dengan memanggil `boxes_lb_to_orig` langsung pada keluaran model; tandai `@pytest.mark.slow`).
- [ ] **Step 2–4:** FAIL → implementasi (`torch.inference_mode()`) → PASS.
- [ ] **Step 5:** `git commit -m "feat(api): add mock and torch grounding engines"`

### Task 5: Endpoint `/api/v1/ground`, audit, ekspor OpenAPI

**Files:**
- Create: `app/api/ground.py`, `app/services/grounding_service.py`, `app/services/audit.py`, `app/services/render.py`, `scripts/export_openapi.py`, `docs/api/openapi.json` (root repo), `tests/test_ground.py`, `tests/test_openapi_sync.py`, `tests/test_no_disk_writes.py`
- Modify: `app/schemas.py`, `app/main.py`

**Interfaces:**
- Consumes: T2 `decode_upload`, `check_chest_xray`; T3 `require_verified_doctor`; T4 `Engine`.
- Produces:
  - Form: `image: UploadFile`, `prompt: str`, `confidence_threshold: float | None (0..1)`, `return_image: bool = False`, `return_attention: bool = True`.
  - `GroundResponse` — field & nama persis contoh PRD §8.5: `status: Literal["success"], request_id, model_version, prompt_original_id, prompt_translated_en, finding_detected: bool, confidence_score: float, threshold_used: float, bbox_normalized: list[float] (len 4), bbox_pixels: list[int] (len 4), image_size: list[int] ([w, h]), attention_map: list[list[float]] | None, grounded_image_base64: str | None, warnings: list[Literal["QUERY_OUT_OF_VOCAB"]], inference_time_ms: int, retention_policy: Literal["zero_retention_purged"]`.
  - `ground(data: bytes, prompt: str, threshold: float | None, return_image: bool, return_attention: bool, engine: Engine, request_id: str) -> GroundResponse` — seluruh isi dalam `try/finally` yang `del` buffer/array/tensor dan `torch.cuda.empty_cache()` bila CUDA.
  - `render_png(gray, bbox_px, label, confidence) -> bytes` (Pillow, di memori; menanam teks disclaimer pendek PRD §5.3) — hanya bila `return_image=true`.
  - `AuditClient.insert(doctor_id, http_status, latency_ms, model_version, input_format, finding_detected)` → POST `rest/v1/inference_audit_logs` (service role), dijalankan sebagai `BackgroundTasks`; kegagalan hanya di-log sebagai `audit_failed` tanpa payload. Audit juga dicatat untuk respons error setelah auth (status kode saja).
  - `python scripts/export_openapi.py` menulis `docs/api/openapi.json` (sorted keys, indent 2).

- [ ] **Step 1: Tes gagal** (`dependency_overrides` untuk auth + MockEngine; `respx` untuk audit):
  - `test_ground_success_shape` — semua field PRD §8.5 ada; `retention_policy == "zero_retention_purged"`; `grounded_image_base64 is None`.
  - `test_ground_not_found_when_below_threshold` — prompt "pneumotoraks" → `finding_detected is False`, bbox tetap ada.
  - `test_custom_threshold_used`.
  - `test_prompt_whitespace_400`, `test_prompt_201_chars_400`, `test_prompt_200_emoji_ok`.
  - `test_missing_image_field_422_uniform`.
  - `test_out_of_vocab_warning` — "foto kucing" → `warnings == ["QUERY_OUT_OF_VOCAB"]`.
  - `test_return_image_png_base64` — decode base64 → magic PNG.
  - `test_audit_payload_has_no_prompt` — body POST audit tepat 7 kolom FR-SEC-04 (tanpa `prompt`).
  - `test_no_disk_writes` — monkeypatch `builtins.open`, `os.open`, `tempfile.*`, `PIL.Image.Image.save` ke path → raise bila dipanggil dengan path selama request.
  - `test_openapi_in_sync` — `app.openapi()` == isi `docs/api/openapi.json`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi; router hanya memanggil service. Baca `UploadFile` sekali dengan `await image.read(max_bytes + 1)` lalu `await image.close()`; `len > max_bytes` → 413.
- [ ] **Step 4:** `pytest -q` → PASS; `python scripts/export_openapi.py`.
- [ ] **Step 5:** `git add services/inference docs/api/openapi.json; git commit -m "feat(api): add grounding endpoint with zero-retention and audit log"`. Beri tahu PIC web bahwa kontrak terkunci.

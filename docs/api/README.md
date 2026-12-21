# ThoraxGround Inference API

Dokumentasi untuk tim web. Kontrak resmi ada di [`openapi.json`](openapi.json); file ini menjelaskan cara memakainya.
Saat server lokal berjalan, dokumentasi interaktif tersedia di `http://localhost:8000/docs` (Swagger UI).

```powershell
cd services/inference; .venv\Scripts\Activate.ps1
uvicorn app.main:app --port 8000      # model dimuat sekali saat startup (±10 s di CPU)
```

| Endpoint | Auth | Fungsi |
|---|---|---|
| `GET /health` | publik | status server & model |
| `POST /api/v1/ground` | `Authorization: Bearer <access token Supabase>` | grounding kueri pada CXR |
| `POST /api/v1/screen` | Bearer | skrining 14 kelas temuan sekaligus (satu encoding citra) |
| `POST /api/v1/preprocess` | Bearer | DICOM (atau JPG/PNG) → PNG grayscale 8-bit lossless (`image/png`) |

Setiap respons membawa header `X-Request-ID` (sama dengan `request_id` di body).

### Autentikasi

Token = `access_token` sesi Supabase dokter (di web: `supabase.auth.getSession()`). Server:
1. memverifikasi JWT lewat JWKS `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` (ES256/RS256; HS256 hanya bila `SUPABASE_JWT_SECRET` diset), `aud = authenticated`;
2. mengecek `doctor_profiles.verification_status = 'verified'` (di-cache 60 s);
3. membatasi 20 request/menit per dokter;
4. mencatat audit ke `inference_audit_logs` (hanya `doctor_id, http_status, latency_ms, model_version, input_format, finding_detected`; tanpa kueri/citra);
5. (PRD v1.2) setelah `ground`/`screen` sukses, menyimpan riwayat di latar belakang: citra sebagai PNG grayscale ke bucket privat `cxr-images/<doctor_id>/<record_id>.png` dan hasilnya ke `analysis_records`. Respons memuat `record_id` dan `retention_policy: "stored"`. Riwayat yang lebih tua dari `RETENTION_DAYS` (default 30) dihapus otomatis. `STORE_HISTORY=false` mematikannya (`retention_policy: "zero_retention_purged"`, `record_id: null`).

Untuk mengembangkan UI tanpa Supabase: `AUTH_DISABLED=true` (jangan pernah di deployment).

---

## `GET /health`

```json
{ "status": "ok", "cuda_available": false, "model_version": "thoraxground-dn121-dbiobert-v1.0", "warm": true }
```

`warm: true` berarti model sudah dimuat. Pakai untuk indikator "server sedang dipanaskan" (cold start Cloud Run).

---

## `POST /api/v1/ground`

`Content-Type: multipart/form-data`

| Field | Tipe | Wajib | Default | Keterangan |
|---|---|---|---|---|
| `image` | file | ya | — | JPG/PNG ≤ 10 MB, DICOM ≤ 25 MB. Format dicek dari **magic bytes**, bukan nama/MIME file. |
| `prompt` | string | ya | — | Kueri Bahasa Indonesia, 3–200 karakter (setelah trim). |
| `confidence_threshold` | float 0–1 | tidak | ambang terkalibrasi di checkpoint; bila tidak ada, env `DEFAULT_THRESHOLD`, lalu `0.50` | Ambang `finding_detected` = `confidence ≥ ambang` dan kelas ≠ No finding dan `prob_no_finding < prob_nofind_threshold_used`. Respons mengembalikan kedua ambang; klien harus memakai aturan yang sama. |
| `return_image` | bool | tidak | `false` | `true` → server mengembalikan dua PNG base64: bbox + label (`grounded_image_base64`) dan heatmap atensi + bbox (`heatmap_image_base64`), masing-masing dengan strip disclaimer. |
| `return_attention` | bool | tidak | `true` | `true` → `attention_map` 16×16 ikut dikirim. |

### Respons 200 (contoh nyata, `foto_uji2.dicom`, CPU)

```json
{
  "status": "success",
  "request_id": "040e2cce-dfde-4169-ac4f-9aecd5a31489",
  "model_version": "thoraxground-dn121-dbiobert-v1.0",
  "prompt_original_id": "Lokalisasi pembesaran jantung",
  "prompt_translated_en": "cardiomegaly localization",
  "finding_detected": true,
  "confidence_score": 0.9673,
  "threshold_used": 0.5,
  "class_id": 3,
  "class_name": "Cardiomegaly",
  "prob_no_finding": 0.0379,
  "bbox_normalized": [0.3481, 0.4752, 0.778, 0.6012],
  "bbox_pixels": [876, 1438, 1958, 1820],
  "image_size": [2517, 3028],
  "input_format": "dicom",
  "attention_map": null,
  "grounded_image_base64": "iVBORw0KGgo...",
  "heatmap_image_base64": "iVBORw0KGgo...",
  "warnings": [],
  "inference_time_ms": 1147,
  "retention_policy": "zero_retention_purged"
}
```

| Field | Arti |
|---|---|
| `finding_detected` | `false` → tampilkan "Tidak ditemukan temuan signifikan" dan **jangan** gambar kotak (bbox tetap dikirim untuk debugging). |
| `confidence_score` | 0–1, tampilkan sebagai badge. |
| `bbox_normalized` | `[x1, y1, x2, y2]` dalam [0,1] relatif terhadap citra **asli**. Ini yang dipakai canvas: `x = x1 * canvas.width`, dst. |
| `bbox_pixels` | Kotak yang sama dalam piksel citra asli. |
| `image_size` | `[width, height]` citra asli. |
| `class_name` / `class_id` | Kelas VinBigData yang dipilih model (14 = `No finding`). |
| `prob_no_finding` | Probabilitas "tidak ada temuan". |
| `prompt_translated_en` | Hasil terjemahan; tampilkan untuk transparansi. |
| `attention_map` | `float[16][16]`, di-upsample ke ukuran citra untuk overlay heatmap. `null` bila `return_attention=false`. |
| `grounded_image_base64` | PNG base64 bila `return_image=true`, selain itu `null`. |
| `heatmap_image_base64` | PNG base64 heatmap atensi (JET) di atas citra + bbox + strip disclaimer, bila `return_image=true`; selain itu `null`. |
| `warnings` | `["QUERY_OUT_OF_VOCAB"]` bila terjemahan tidak memuat istilah temuan yang dikenal → UI menyarankan chip. |

Konvensi PA/AP: sisi **kiri gambar = paru kanan pasien**.

### Kode error

Semua error berformat `{"status": "error", "error_code": "...", "message": "<Bahasa Indonesia>", "request_id": "..."}`.

| HTTP | `error_code` | Penyebab |
|---|---|---|
| 400 | `INVALID_PROMPT` | Kueri < 3 atau > 200 karakter |
| 401 | `UNAUTHORIZED` | Token tidak ada, kedaluwarsa, signature/audience salah, atau JWKS tak terjangkau |
| 403 | `UNVERIFIED_DOCTOR` | Profil dokter belum/tidak terverifikasi STR |
| 413 | `PAYLOAD_TOO_LARGE` | File melebihi batas |
| 415 | `UNSUPPORTED_MEDIA` | Bukan JPG/PNG/DICOM atau file rusak |
| 422 | `NOT_CHEST_XRAY` | Gagal cek CXR (berwarna, rasio aspek di luar 0,6–1,6, atau sisi < 256 px) |
| 422 | `UNPROCESSABLE_ENTITY` | Field multipart hilang / tidak valid |
| 429 | `RATE_LIMITED` | > 20 request/menit per dokter |
| 500 | `INFERENCE_ERROR` | Error tak terduga di server |

### Contoh pemanggilan

```bash
curl -X POST http://localhost:8000/api/v1/ground \
  -H "Authorization: Bearer $TOKEN" \
  -F "image=@services/inference/tests/samples/foto_uji2.dicom" \
  -F "prompt=Lokalisasi pembesaran jantung" \
  -F "return_attention=false"
```

```ts
const form = new FormData();
form.append("image", file);              // File dari <input type="file">
form.append("prompt", prompt);
const res = await fetch(`${API_URL}/api/v1/ground`, {
  method: "POST",
  body: form,
  headers: { Authorization: `Bearer ${session.access_token}` },
});
const body = await res.json();           // GroundResponse | ErrorResponse
```

---

## `POST /api/v1/screen`

Field: `image` (wajib), `confidence_threshold` (opsional, default sama dengan `ground`). Tidak ada kueri: setiap kelas memakai frasa kanoniknya (frasa val/test tanpa lokasi), tanpa terjemahan. Di CPU latensinya ±1–2 s, setara satu kueri.

Respons: `threshold_used`, `prob_nofind_threshold_used`, `image_size`, `input_format`, `record_id`, `retention_policy`, dan `findings` (14 item, urut `query_class_id` 0–13). Setiap item berisi `query_class_id`, `query_class_name`, `prompt_en`, `finding_detected`, `confidence_score`, `class_id`/`class_name` (kelas prediksi model untuk frasa itu), `prob_no_finding`, `bbox_normalized`, `location`, dan `attention_map` 16×16.

`location` (juga ada di `ground`) = `{side: right|left|central, zone: upper|mid|lower}` dari pusat bbox, dalam istilah **pasien**: sisi kiri citra = paru kanan.

## `POST /api/v1/preprocess`

Field: `image`. Mengembalikan `image/png` grayscale 8-bit hasil windowing DICOM. Pikselnya identik dengan yang dipakai model saat menerima DICOM langsung (diuji), jadi web cukup mengunggah DICOM sekali lalu memakai PNG ini untuk pratinjau dan semua analisis berikutnya. Tidak disimpan dan tidak diaudit.

## Catatan untuk web

- **Gambar overlay sebaiknya digambar di canvas klien** dari `bbox_normalized` (PRD FR-WEB-06). `return_image=true` mengembalikan dua PNG beresolusi penuh: untuk CXR 2500×3000, base64-nya ±9–11 MB per gambar, jadi ±20 MB per respons. Pakai hanya untuk demo/debug.
- Citra dan kueri tidak pernah ditulis ke disk lokal atau log. Penyimpanan hanya riwayat di Supabase (bucket privat + `analysis_records`, lihat Autentikasi poin 5).
- CORS saat ini hanya mengizinkan `http://localhost:3000` (env `CORS_ORIGINS`).

## Belum diimplementasikan

- `504 TIMEOUT` dari server (klien web sudah memperlakukan timeout 60 s sebagai `TIMEOUT`).
- Checkpoint `parameter_finetune.pt` tidak menyimpan `calibrated_conf_threshold`, jadi ambang default saat ini 0,50 (fallback). Checkpoint `ml/runs/training3` menyimpan 0,70 (kalibrasi validation).
- Rate limit disimpan di memori per instans; bila Cloud Run berjalan > 1 instans, batasnya per instans.

Kontrak di-generate ulang dengan `python services/inference/scripts/export_openapi.py`; tes `test_openapi_sync` gagal bila lupa.

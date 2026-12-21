# AGENTS.md — ThoraxGround

Panduan untuk AI coding agent (Claude Code, Codex, Gemini CLI, Cursor, dll.) dan anggota tim yang bekerja di repo ini. Baca file ini sebelum mengubah apa pun.

## 1. Konteks proyek

- **Apa:** ThoraxGround, aplikasi web *visual grounding* rontgen dada (CXR). Dokter mengunggah CXR dan menulis kueri Bahasa Indonesia, lalu sistem mengembalikan bounding box + confidence (atau status "tidak ditemukan").
- **Untuk apa:** Final project mata kuliah Computer Vision, track Visual Grounding. Kelompok Konpolusi: Sendy Dwi Wijaya, Glen David Hadiono.
- **Sumber kebenaran:** [`PRD.md`](PRD.md) (v1.1). Bila kode dan PRD bertentangan, **tanyakan dulu**; jangan diam-diam menyimpang. Rubrik penilaian ada di `CV_Final_Project_Brief_and_Rubric.pdf`.
- **Prioritas penilaian:** pendekatan teknis 25%, orisinalitas 15%, aplikasi 15%, evaluasi 15%, dataset 10%, laporan 10%, related work 5%, presentasi 5%. Kerjakan fitur *Must* sebelum *Should/Could*.

## 2. Struktur repo (target)

```
.
├── PRD.md / AGENTS.md / README.md / LICENSE / THIRD_PARTY_NOTICES.md
├── apps/web/                 # Next.js (App Router, TypeScript, Tailwind) + @supabase/ssr
├── services/inference/       # FastAPI + PyTorch inference service
│   ├── app/                  # main.py, api/, core/ (auth, config), inference/, translation/
│   ├── tests/                # pytest
│   └── Dockerfile
├── ml/                       # data prep, training, evaluasi (modul .py + notebook tipis)
│   ├── thoraxground/         # paket Python bersama: model, dataset, losses, metrics, bbox utils
│   ├── data/                 # splits/*.csv dan phrases.yaml (di-commit); data mentah TIDAK di-commit
│   ├── notebooks/            # notebook Colab/Kaggle yang hanya memanggil modul
│   └── runs/<run_id>/        # config.yaml + metrics.json (checkpoint TIDAK di-commit)
├── supabase/                 # migrations/*.sql, seed.sql (STR sintetis)
├── docs/                     # api/openapi.json, diagram, laporan, slide
└── docker-compose.yml        # jalur demo lokal (T0)
```

Kode model (arsitektur, preprocessing, pemetaan bbox) **harus satu sumber** di `ml/thoraxground/` dan dipakai oleh training maupun `services/inference`. Jangan menyalin-tempel logika letterbox/normalisasi ke dua tempat.

## 3. Stack & versi

| Lapisan | Teknologi |
|---|---|
| Model | PyTorch, `torchxrayvision` (DenseNet-121), `transformers` (`nlpie/distil-biobert`, `Helsinki-NLP/opus-mt-id-en`), `albumentations`, `ensemble-boxes` (WBF) |
| API | Python 3.11, FastAPI, Pydantic v2, Uvicorn, `PyJWT` + JWKS Supabase |
| Web | Next.js (App Router) + TypeScript strict, Tailwind, `@supabase/ssr` |
| DB/Auth | Supabase (Postgres + RLS) |
| Deploy | Docker → GCP Artifact Registry → Cloud Run (CPU wajib, GPU L4 opsional); web di Vercel |
| Tes | `pytest`, Vitest, Playwright |

Kunci versi dependensi (`requirements.txt` dengan versi pin / `uv.lock`, `package-lock.json`). Jangan menambah dependensi besar tanpa alasan yang ditulis di PR/commit.

## 4. Perintah (perbarui begitu tersedia)

```powershell
# Inference service
cd services/inference; python -m venv .venv; .venv\Scripts\Activate.ps1; pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
pytest -q

# ML
python -m ml.thoraxground.prepare --config ml/configs/data.yaml   # WBF + split + pasangan frasa
python -m ml.thoraxground.train   --config ml/configs/train.yaml
python -m ml.thoraxground.eval    --ckpt <path> --split test       # tulis metrics.json

# Web
cd apps/web; npm install; npm run dev; npm run lint; npm test; npx playwright test

# Semua lokal
docker compose up --build
```

Jalankan tes yang relevan sebelum menyatakan pekerjaan selesai. Bila ada perintah yang gagal, laporkan output-nya; jangan diklaim lolos.

## 5. Aturan keras (jangan dilanggar)

### Privasi (PRD v1.2: riwayat berbatas waktu, menggantikan zero-retention v1.1)
1. **Jangan pernah** menulis citra unggahan, hasil overlay, atau teks kueri ke disk (`/tmp` juga) atau log. Proses di memori (`bytes`, `io.BytesIO`, `np.ndarray`). Satu-satunya penyimpanan adalah riwayat (aturan 4).
2. Endpoint inferensi wajib memakai `try/finally` untuk membersihkan buffer/tensor milik request.
3. Logging aplikasi hanya mencatat `request_id, path, status, latency_ms`. Jangan log body request, kueri, atau base64.
4. Riwayat hanya ditulis FastAPI (service role): citra sebagai PNG grayscale 8-bit (**tanpa** tag DICOM/EXIF) di bucket privat `cxr-images/<doctor_id>/…` dan hasil di `analysis_records`; dihapus setelah `RETENTION_DAYS`. Akses lewat RLS (pemilik atau superadmin) dan signed URL; jangan pernah membuat bucket publik atau menyimpan DICOM mentah. `inference_audit_logs` tetap metadata teknis saja.
5. Data STR di `seed.sql` **sintetis**. Jangan pernah memakai nomor STR/SIP atau nama dokter asli.

### Keamanan
6. Secret (`SUPABASE_SERVICE_ROLE_KEY`, dsb.) hanya lewat environment / Secret Manager. Jangan di-commit, jangan di Dockerfile, dan jangan di kode klien. Sediakan `.env.example` berisi placeholder.
7. Service role key **hanya** dipakai di FastAPI/server, tidak pernah di browser.
8. Validasi file dengan **magic bytes** + batas ukuran sebelum decode; jangan percaya ekstensi/MIME dari klien.
9. CORS hanya untuk domain web resmi + `http://localhost:3000`.
9a. Role `superadmin` hanya dipromosikan lewat SQL (`supabase/snippets/promote_superadmin.sql`); izin admin diperiksa di database (`is_superadmin()`, RPC `admin_set_doctor`), bukan hanya di UI.

### Kebenaran ML
10. **Horizontal flip dilarang** di augmentasi (anatomi asimetris; prompt "kanan/kiri"). Konvensi PA/AP: sisi kiri gambar = paru **kanan** pasien.
11. Split train/val/test **tetap** (file di `ml/data/splits/`, seed tetap). Jangan pernah tuning hiperparameter/threshold pada test set; kalibrasi threshold di validation.
12. Normalisasi input harus cocok dengan bobot backbone yang dipakai (TorchXRayVision: 1 kanal, [-1024, 1024]; ImageNet: 3 kanal mean/std ImageNet). Konfigurasinya disimpan bersama checkpoint.
13. Koordinat bbox internal selalu `xyxy` ternormalisasi [0,1] relatif terhadap citra **asli** (setelah inverse letterbox). Setiap perubahan pada pemetaan bbox wajib disertai unit test round-trip.
14. Angka metrik di README/laporan harus berasal dari `ml/runs/*/metrics.json` yang benar-benar dihasilkan. **Jangan mengarang atau membulatkan-ke-atas hasil.**

### Integritas akademik (rubrik §7)
15. Kode yang diadaptasi dari sumber luar diberi komentar di atasnya:
    `# Adapted from: <URL> (<lisensi>) — <apa yang diubah>`
    lalu dicatat di `THIRD_PARTY_NOTICES.md`. Hal yang sama berlaku untuk bobot model dan dataset.
16. Jangan menyalin notebook Kaggle/tutorial secara utuh.

### Medis
17. Disclaimer klinis (PRD §5.3) wajib tampil di UI dan tertanam di PNG ekspor. Jangan menulis teks UI yang mengklaim "diagnosis".

## 6. Konvensi kode

- **Bahasa:** kode, nama variabel, docstring, dan commit dalam **Bahasa Inggris**. Teks UI, pesan error API (`message`), dan dokumentasi pengguna dalam **Bahasa Indonesia**.
- **Python:** type hints wajib, `ruff` + `ruff format`, Pydantic untuk skema request/response, tidak ada logika model di router (router → service → `thoraxground` package). `torch.inference_mode()` di jalur inferensi. Model dimuat **sekali** saat startup (lifespan), bukan per request.
- **TypeScript:** `strict: true`, tanpa `any`; tipe respons API di-generate atau diturunkan dari `docs/api/openapi.json`. Komponen server secara default, `"use client"` hanya untuk upload/canvas/interaksi.
- **API:** format error seragam `{status, error_code, message, request_id}` sesuai PRD §8.6. Mengubah kontrak = memperbarui `openapi.json` + tipe frontend + tes dalam commit yang sama.
- **Overlay:** digambar di canvas klien dari `bbox_normalized`; server hanya mengembalikan PNG bila `return_image=true`.
- **Notebook:** tipis; logika hidup di modul `.py` yang di-import. Bersihkan output sebelum commit (atau pakai `nbstripout`).
- **Ukuran file:** jangan commit dataset, checkpoint (`*.pt`, `*.pth`, `*.onnx`), atau `.env`. Tambahkan ke `.gitignore`.

## 7. Git

- ⚠️ Saat ini folder ini berada di dalam repo git yang berakar di **home directory** (`C:/Users/Glen`). Sebelum commit pertama, buat repo terpisah di folder proyek (`git init` di sini) agar file pribadi di home tidak ikut ter-commit. Agent **tidak boleh** menjalankan `git add .` di repo home.
- Branch per fitur (`feat/…`, `fix/…`, `ml/…`), commit kecil, pesan imperatif dalam Bahasa Inggris.
- Jangan commit/push tanpa diminta.

## 8. Definition of Done

Sebuah tugas selesai bila:
1. kode + tes relevan lolos secara lokal;
2. tidak melanggar aturan §5;
3. kontrak API/tipe sinkron;
4. README/PRD diperbarui bila perilaku atau perintah berubah;
5. untuk ML: `metrics.json` + `config.yaml` tersimpan dan dapat direproduksi dengan satu perintah.

## 9. Skills terpasang

Skill pihak ketiga sudah terpasang di [`.claude/skills/`](.claude/skills/). Sumber, commit, dan alasan skill yang tidak dipasang dicatat di [`.claude/skills/SOURCES.md`](.claude/skills/SOURCES.md).

| Area | Skill |
|---|---|
| API | `fastapi` |
| Web/UI | `vercel-react-best-practices`, `web-design-guidelines`, `ui-ux-pro-max` (Next.js 16.3+ juga membuat agent rules sendiri lewat `next dev`) |
| DB/Auth | `supabase`, `supabase-postgres-best-practices` |
| Deploy | `cloud-run-basics` |
| ML & data | `transformers`, `scikit-learn`, `matplotlib`, `pydicom` |
| Tes E2E | `webapp-testing` (Playwright) |
| Proses | `writing-plans`, `test-driven-development`, `systematic-debugging` |
| Laporan/slide | `docx`, `pdf`, `pptx` (built-in Claude) |

Aturan pemakaian skill:
- Aturan di `AGENTS.md` dan `PRD.md` **menang** bila bertentangan dengan isi skill. Contoh: zero-retention mengalahkan saran logging/telemetry; arsitektur di PRD mengalahkan saran FastAPI Cloud/Vercel Analytics.
- Skill K-Dense meminta sitasi paper mereka bila "berkontribusi". **Jangan** menambahkan sitasi itu ke laporan tanpa persetujuan tim.
- Skill `supabase` boleh mengusulkan pengiriman feedback/issue ke GitHub; selalu **tanya dulu** dan jangan pernah menyertakan data proyek.
- Jangan memasang skill baru tanpa membaca `SKILL.md`-nya; catat skill baru di `SOURCES.md`.

# ThoraxGround

Visual grounding rontgen dada (CXR) dengan kueri Bahasa Indonesia. Final project Computer Vision, kelompok Konpolusi. Spesifikasi: [PRD.md](PRD.md). Panduan kontributor/agent: [AGENTS.md](AGENTS.md).

> Prototipe akademik. Hasil lokalisasi **bukan** diagnosis klinis.

| Bagian | Folder | Dokumentasi |
|---|---|---|
| Model & training | `ml/` | — |
| API inferensi (FastAPI) | `services/inference/` | [docs/api/README.md](docs/api/README.md) |
| Database & auth (Supabase) | `supabase/` | migrasi + seed STR sintetis |
| Web (Next.js) | `apps/web/` | — |

## Menjalankan lokal

Prasyarat: Python 3.11, Node 24, Docker Desktop (untuk Supabase lokal dan compose), checkpoint di `services/inference/model_artifacts/parameter_finetune.pt`.

```powershell
# 1. Supabase lokal (Postgres + Auth); menerapkan migrasi dan seed STR sintetis
npx supabase start
npx supabase status          # salin API URL, anon key, service_role key

# 2a. Semua dalam container
cp .env.example .env         # isi key dari langkah 1
docker compose up --build    # web http://localhost:3000, API http://localhost:8000

# 2b. Atau tanpa container
cd services/inference; cp .env.example .env   # isi SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY
.venv\Scripts\Activate.ps1; uvicorn app.main:app --port 8000
cd apps/web; cp .env.example .env.local; npm install; npm run dev
```

Daftar akun di `/register` memakai STR sintetis dari [`supabase/seed.sql`](supabase/seed.sql), misalnya `9999000000000001`. [`seed.demo.sql`](supabase/seed.demo.sql) membuat dua akun lokal (data fiktif, **hanya lokal**):

| Role | Email | Password | Akses |
|---|---|---|---|
| Dokter | `demo@thoraxground.test` | `demo-thoraxground` | Workspace, riwayat miliknya |
| Superadmin | `admin@thoraxground.test` | `admin-thoraxground` | + riwayat semua dokter, `/admin` (akun dokter & log aktivitas) |

Database yang sudah berjalan cukup diperbarui dengan `npx supabase migration up` (tanpa menghapus data); `npx supabase db reset` menerapkan migrasi + kedua seed dari awal. Di proyek hosted, promosikan superadmin dengan [`supabase/snippets/promote_superadmin.sql`](supabase/snippets/promote_superadmin.sql).

Fitur v1.2 (PRD §0a): skrining 14 temuan, deskripsi lokasi, draf analisis yang bisa diedit, laporan PDF, praproses DICOM → PNG, riwayat tersimpan (citra PNG + hasil, dihapus otomatis setelah 30 hari), log aktivitas, dan role.

## Tes

```powershell
cd services/inference; pytest -q                        # API (THORAXGROUND_SLOW=1 untuk model asli)
cd apps/web; npm test; npm run lint; npm run typecheck   # web
npx supabase test db                                     # skema, RLS, cek STR (pgTAP)
```

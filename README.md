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

Daftar akun di `/register` memakai STR sintetis dari [`supabase/seed.sql`](supabase/seed.sql), misalnya `9999000000000001` (`...0005` dipakai akun demo `demo@thoraxground.test` dari [`seed.demo.sql`](supabase/seed.demo.sql)).

## Tes

```powershell
cd services/inference; pytest -q                        # API (THORAXGROUND_SLOW=1 untuk model asli)
cd apps/web; npm test; npm run lint; npm run typecheck   # web
npx supabase test db                                     # skema, RLS, cek STR (pgTAP)
```

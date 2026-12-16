# Plan 03 — Supabase & Web App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Skema Supabase (registry STR sintetis, profil dokter, audit log) dengan RLS, plus web Next.js yang menangani registrasi/login, gerbang disclaimer, unggah + kueri, tampilan side-by-side di canvas, unduh PNG, dan status error/pemanasan.

**Architecture:** Supabase menyimpan identitas & metadata saja. Next.js (App Router, server components default) menangani auth via `@supabase/ssr`; workspace adalah satu client island yang mengirim multipart **langsung** ke FastAPI dengan Bearer JWT. Overlay digambar di canvas dari `bbox_normalized`. Tipe API di-generate dari `docs/api/openapi.json`.

**Tech Stack:** Supabase CLI (Postgres, pgTAP), Next.js App Router + TypeScript strict, Tailwind, `@supabase/ssr`, `openapi-typescript`, Vitest + Testing Library.

**Spec:** `PRD.md` §5 (FR-AUTH, FR-WEB, §5.3, §5.5), §8.4, §8.6, NFR-UX-01; `AGENTS.md` §5–6. Skill: `supabase`, `supabase-postgres-best-practices`, `vercel-react-best-practices`, `web-design-guidelines`.

## Global Constraints

- Tidak ada tabel/kolom untuk citra, kueri, atau hasil; tidak ada halaman riwayat; tidak ada `localStorage`/`sessionStorage`/IndexedDB untuk citra, kueri, atau hasil.
- STR: setelah membuang spasi dan `-`, harus cocok `^[0-9]{16}$`; ada di `mock_str_registry` dengan `is_active = true` dan `valid_until >= current_date`; belum dipakai akun lain. Pengecekan otoritatif di DB (`security definer`).
- Seed STR **sintetis**: semua nomor berawalan `9999`; nama jelas fiktif.
- Service role key tidak pernah ada di `apps/web` (hanya `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`/publishable key, `NEXT_PUBLIC_API_BASE_URL`).
- Teks UI Bahasa Indonesia; tidak ada kata "diagnosis" sebagai klaim. Disclaimer PRD §5.3 verbatim, di modal + footer + tertanam di PNG ekspor.
- Unggah: ≤ 10 MB, MIME `image/png|image/jpeg` **dan** ekstensi `.png|.jpg|.jpeg`. Prompt 3–200 karakter (setelah trim).
- 8 chip persis PRD §5.5 (label + prompt otomatis ID).
- Nama file ekspor: `thoraxground_result_<timestamp>.png`, `<timestamp>` = `YYYYMMDD-HHmmss` waktu lokal.
- TypeScript `strict`, tanpa `any`.

## Review Focus

1. **Logout / "Analisis Baru" saat request berjalan** → request di-`abort()` dan respons yang datang terlambat tidak menimpa state kosong (T5).
2. **Cold start** (`/health` lambat, 504, atau `fetch` timeout 60 s) → status "server sedang dipanaskan" + tombol "Coba lagi", bukan error generik (T5, T7).
3. **Access token kedaluwarsa di tengah sesi** → 401 memicu satu kali `refreshSession()` lalu retry; gagal kedua → redirect `/login` (T4).
4. **Citra besar (mis. 4000×5000)** → canvas ekspor dibatasi sisi panjang 4096 px dan bbox diskalakan; tidak crash di tablet (T6).
5. **Double-submit** (klik ganda / Enter + klik) → hanya satu request (tombol nonaktif saat `submitting`) (T5).

---

### Task 1: Skema Supabase, RLS, fungsi registrasi, seed

**Files:**
- Create: `supabase/config.toml` (via `supabase init`), `supabase/migrations/20261209000000_init.sql`, `supabase/seed.sql`, `supabase/tests/{registry_test,profiles_rls_test,audit_rls_test}.sql`

**Interfaces:**
- Produces:
  - Tabel sesuai PRD §8.4: `mock_str_registry(str_number char(16) pk, registered_name text, qualification text, is_active bool, valid_until date)`, `doctor_profiles(user_id uuid pk references auth.users on delete cascade, full_name text, str_number char(16) unique references mock_str_registry, sip_number text, hospital_clinic text, verification_status text check in ('verified','rejected','pending'), verified_at timestamptz)`, `inference_audit_logs(log_id bigint generated always as identity pk, doctor_id uuid references doctor_profiles(user_id) on delete cascade, request_timestamp timestamptz default now(), http_status int, latency_ms int, model_version text, input_format text, finding_detected bool)` + index `(doctor_id, request_timestamp desc)`.
  - `public.normalize_str(p text) returns text` (immutable; buang spasi & `-`).
  - `public.check_str(p_str text) returns text` (`security definer`, `set search_path = ''`, executable oleh `anon`/`authenticated`) → salah satu: `'ok' | 'invalid_format' | 'not_found' | 'inactive' | 'expired' | 'taken'`.
  - Trigger `on_auth_user_created` (`after insert on auth.users`) → fungsi `security definer` membaca `raw_user_meta_data` (`full_name, str_number, sip_number, hospital_clinic`), memanggil `check_str`; bukan `'ok'` → `raise exception` (membatalkan signUp); `'ok'` → insert profil `verified`, `verified_at = now()`.
  - RLS: `mock_str_registry` aktif tanpa policy; `doctor_profiles` SELECT/UPDATE `(select auth.uid()) = user_id`, UPDATE tidak boleh mengubah `str_number`/`verification_status` (kolom privilege: `grant update (full_name, sip_number, hospital_clinic)`); tanpa policy INSERT; `inference_audit_logs` SELECT pemilik, tanpa INSERT untuk `authenticated` (service role bypass RLS).
  - Seed: ≥ 5 STR aktif valid, 1 `is_active=false`, 1 `valid_until` lampau; semua `9999…`.

- [ ] **Step 1: Tes pgTAP gagal:**
  - `registry_test`: `check_str('9999000000000001') = 'ok'`; `'9999-0000-0000-0001'` → `'ok'`; `'123'` → `'invalid_format'`; nomor tak terdaftar → `'not_found'`; inactive/expired sesuai; STR yang sudah di profil → `'taken'`; `anon` tidak bisa `select` dari `mock_str_registry`.
  - `profiles_rls_test`: insert ke `auth.users` dengan metadata valid → profil `verified`; metadata STR invalid → `throws_ok`; user A tidak bisa membaca profil user B; user tidak bisa `update ... set verification_status`.
  - `audit_rls_test`: `authenticated` tidak bisa insert; bisa select miliknya saja.
- [ ] **Step 2:** `supabase start; supabase test db` → FAIL.
- [ ] **Step 3:** Tulis migrasi + seed (pakai skill `supabase-postgres-best-practices`).
- [ ] **Step 4:** `supabase db reset; supabase test db` → PASS. `supabase db lint` bersih.
- [ ] **Step 5:** `git commit -m "feat(db): add STR registry, doctor profiles and audit log with RLS"`

### Task 2: Scaffold Next.js + Supabase SSR + proteksi route

**Files:**
- Create: `apps/web/` (`npx create-next-app@latest --ts --tailwind --app --eslint --src-dir`), `src/lib/supabase/{server,client}.ts`, `src/proxy.ts` (Next ≥16; `middleware.ts` bila versi terpasang ≤15), `src/app/layout.tsx` (lang `id`, tema gelap netral), `src/lib/disclaimer.ts`, `src/lib/chips.ts`, `apps/web/.env.example`, `vitest.config.ts`, `src/lib/__tests__/constants.test.ts`

**Interfaces:**
- Produces:
  - `createServerSupabase(): Promise<SupabaseClient>`; `createBrowserSupabase(): SupabaseClient`
  - Proxy: refresh sesi; `/workspace` tanpa user (`supabase.auth.getUser()`) → redirect `/login?next=/workspace`.
  - `export const DISCLAIMER_TEXT: string` (verbatim PRD §5.3), `export const DISCLAIMER_SHORT = "Bukan diagnosis klinis — alat bantu visualisasi & edukasi."`
  - `export const CHIPS: ReadonlyArray<{ label: string; prompt: string }>` (8 entri PRD §5.5, urutan sama).

- [ ] **Step 1: Tes gagal:** `CHIPS` panjang 8, `CHIPS[0]` = `{label: "Efusi Pleura", prompt: "Deteksi area efusi pleura"}`, `CHIPS[7].label === "Pembesaran Aorta"`, tidak ada label "Edema"; `DISCLAIMER_TEXT` diawali `"ThoraxGround adalah sistem bantu keputusan klinis"` dan memuat `"BUKAN diagnosis klinis resmi"`.
- [ ] **Step 2–4:** `npm test` FAIL → implementasi → PASS; `npm run lint`; `npx tsc --noEmit`.
- [ ] **Step 5:** `git commit -m "feat(web): scaffold Next.js app with Supabase SSR and route guard"`

### Task 3: Registrasi, login, logout

**Files:**
- Create: `src/lib/validation/register.ts`, `src/app/(auth)/register/{page.tsx,actions.ts}`, `src/app/(auth)/login/{page.tsx,actions.ts}`, `src/app/auth/logout/route.ts`, `src/lib/validation/__tests__/register.test.ts`, `src/lib/strErrors.ts`

**Interfaces:**
- Consumes: T1 `check_str`, trigger; T2 clients.
- Produces:
  - `validateRegisterForm(input: RegisterInput): { ok: true; data: RegisterInput } | { ok: false; errors: Partial<Record<keyof RegisterInput, string>> }` dengan `RegisterInput = { fullName; email; password; strNumber; sipNumber; hospitalClinic }` (semua `string`); password ≥ 8; STR dinormalisasi lalu 16 digit.
  - `STR_ERROR_MESSAGES: Record<"invalid_format"|"not_found"|"inactive"|"expired"|"taken", string>` (Bahasa Indonesia).
  - Server action `register(prev, formData)`: validasi → `rpc('check_str')` → pesan spesifik bila bukan `ok` → `auth.signUp({ email, password, options: { data: {...} } })` → redirect `/workspace`. Error trigger (race) → pesan generik "Verifikasi STR gagal, coba lagi".
  - Server action `login`; route `POST /auth/logout` → `signOut()` lalu redirect `/login`.

- [ ] **Step 1: Tes gagal:** `rejects short password`, `normalizes "9999-0000 0000-0001"`, `rejects 15 digits`, `requires all six fields`, `STR_ERROR_MESSAGES covers every check_str code except ok`.
- [ ] **Step 2–4:** FAIL → implementasi → PASS. Uji manual dengan `supabase start` + `npm run dev`: STR seed valid → masuk workspace; STR expired → pesan "STR sudah tidak berlaku".
- [ ] **Step 5:** `git commit -m "feat(web): add STR-verified registration, login and logout"`

### Task 4: Klien API bertipe + validasi input workspace

**Files:**
- Create: `src/lib/api/schema.d.ts` (generated: `npx openapi-typescript ../../docs/api/openapi.json -o src/lib/api/schema.d.ts`, script `npm run gen:api`), `src/lib/api/client.ts`, `src/lib/api/errors.ts`, `src/lib/validation/upload.ts`, `src/lib/api/__tests__/client.test.ts`, `src/lib/validation/__tests__/upload.test.ts`

**Interfaces:**
- Produces:
  - `type GroundResult = components["schemas"]["GroundResponse"]`
  - `type ApiErrorCode` = union kode PRD §8.6 + `"NETWORK"` + `"ABORTED"`
  - `class ApiClientError extends Error { code: ApiErrorCode; status: number; requestId?: string }`
  - `ERROR_MESSAGES: Record<ApiErrorCode, string>` (Bahasa Indonesia, sesuai kolom "Penanganan UI" PRD §8.6)
  - `groundImage(args: { file: File; prompt: string; threshold?: number; getToken: () => Promise<string>; refreshToken: () => Promise<string | null>; signal: AbortSignal; timeoutMs?: number /* 60000 */ }): Promise<GroundResult>` — 401 → `refreshToken()` sekali lalu retry; timeout/504 → `ApiClientError("TIMEOUT")`.
  - `checkHealth(signal: AbortSignal): Promise<{ warm: boolean } | null>`
  - `validateImageFile(file: File): string | null` (pesan error atau null); `validatePrompt(text: string): string | null`

- [ ] **Step 1: Tes gagal** (`fetch` di-stub): `maps 415 body to UNSUPPORTED_MEDIA`, `retries once after 401 then succeeds`, `second 401 throws UNAUTHORIZED`, `timeout throws TIMEOUT`, `abort throws ABORTED`, `sends multipart with prompt and Bearer header`, `rejects .gif`, `rejects png extension with text/plain MIME`, `rejects 10 MB + 1 byte`, `prompt "  ab  " invalid`, `prompt 200 chars valid`.
- [ ] **Step 2–4:** FAIL → implementasi → PASS.
- [ ] **Step 5:** `git commit -m "feat(web): add typed grounding API client and input validation"`

### Task 5: State machine workspace

**Files:**
- Create: `src/lib/workspace/state.ts`, `src/lib/workspace/__tests__/state.test.ts`

**Interfaces:**
- Consumes: T4 `GroundResult`, `ApiClientError`.
- Produces:
  - `type WorkspaceState = { disclaimerAccepted: boolean; file: File | null; previewUrl: string | null; prompt: string; phase: "idle" | "submitting" | "warming" | "success" | "error"; requestSeq: number; result: GroundResult | null; error: { code: ApiErrorCode; message: string } | null; threshold: number | null }`
  - `type WorkspaceAction = {type:"acceptDisclaimer"} | {type:"setFile"; file: File; previewUrl: string} | {type:"setPrompt"; prompt: string} | {type:"submit"} | {type:"warming"; seq: number} | {type:"success"; seq: number; result: GroundResult} | {type:"failure"; seq: number; error: ...} | {type:"setThreshold"; value: number} | {type:"reset"}`
  - `workspaceReducer(s, a): WorkspaceState`; `canSubmit(s): boolean` (disclaimer ✓, file, prompt valid, phase ≠ submitting/warming).
  - Aturan: `submit` menaikkan `requestSeq`; `success`/`failure` dengan `seq` ≠ `requestSeq` diabaikan; `reset` mengembalikan state awal **dengan** `disclaimerAccepted` tetap, menaikkan `requestSeq` (membatalkan respons yang terlambat) dan pemanggil me-`revokeObjectURL`.

- [ ] **Step 1: Tes gagal:** `cannot submit before disclaimer`, `cannot submit while submitting` (double-submit), `late success after reset is ignored`, `failure TIMEOUT moves to error with retry possible`, `reset keeps disclaimer but clears file/prompt/result`, `threshold initialised from result.threshold_used`.
- [ ] **Step 2–4:** FAIL → implementasi → PASS.
- [ ] **Step 5:** `git commit -m "feat(web): add workspace state machine"`

### Task 6: Overlay canvas & ekspor PNG

**Files:**
- Create: `src/lib/overlay/draw.ts`, `src/lib/overlay/__tests__/draw.test.ts`

**Interfaces:**
- Produces:
  - `bboxToCanvas(bbox: [number,number,number,number], w: number, h: number): { x: number; y: number; w: number; h: number }`
  - `exportScale(w: number, h: number, maxSide = 4096): number`
  - `isFindingShown(result: GroundResult, threshold: number): boolean` (`confidence_score >= threshold`)
  - `drawOverlay(ctx: CanvasRenderingContext2D, img: CanvasImageSource, w: number, h: number, result: GroundResult, opts: { threshold: number; showAttention: boolean; embedDisclaimer: boolean }): void` — kotak + label `prompt_translated_en` + badge `confidence` (2 desimal); status "Tidak ditemukan temuan signifikan" bila tidak ditampilkan; heatmap 16×16 di-upsample (bilinear via `drawImage` dari canvas 16×16) alpha 0.4; `embedDisclaimer` menulis `DISCLAIMER_SHORT` + tanggal di pita bawah.
  - `exportFileName(d: Date): string` → `thoraxground_result_YYYYMMDD-HHmmss.png`
  - `downloadResultPng(img, result, opts): Promise<void>` (canvas offscreen ber-skala `exportScale`, `toBlob`, `<a download>`; tidak menyimpan apa pun).

- [ ] **Step 1: Tes gagal** (Vitest + `vitest-canvas-mock` atau ctx palsu yang merekam panggilan): `bboxToCanvas([0.1,0.2,0.5,0.6],1000,500)` → `{x:100,y:100,w:400,h:200}`; `exportScale(4000,5000)` → `4096/5000`; `below threshold draws no rect and writes not-found text`; `embedDisclaimer writes DISCLAIMER_SHORT`; `exportFileName(new Date(2026,0,5,7,8,9)) === "thoraxground_result_20260105-070809.png"`.
- [ ] **Step 2–4:** FAIL → implementasi → PASS.
- [ ] **Step 5:** `git commit -m "feat(web): add canvas overlay rendering and PNG export"`

### Task 7: UI workspace (Must)

**Files:**
- Create: `src/app/workspace/page.tsx` (server: ambil profil, render header + `<Workspace/>`), `src/components/workspace/{Workspace,DisclaimerModal,UploadDropzone,PromptInput,ChipList,ResultPanels,ServerStatus,ErrorBanner,ProfileHeader,DisclaimerFooter}.tsx`, `src/components/workspace/__tests__/Workspace.test.tsx`

**Interfaces:**
- Consumes: T2–T6.
- Produces: halaman `/workspace` 3 langkah (Unggah → Tanya → Lihat). `Workspace` (`"use client"`) memakai `useReducer(workspaceReducer)`; `ServerStatus` memanggil `checkHealth` saat mount dan menampilkan "Server sedang dipanaskan…" sampai `warm`; `ProfileHeader` (Should FR-AUTH-05) nama, RS, badge "STR Terverifikasi", tombol Keluar (form POST `/auth/logout`, sebelum itu `dispatch({type:"reset"})` + abort).

- [ ] **Step 1: Tes gagal** (Testing Library, API client di-mock): `analyze button disabled until disclaimer checked`, `clicking chip fills prompt`, `shows side-by-side and confidence on success`, `shows "Tidak ditemukan temuan signifikan" when finding_detected false`, `shows prompt_translated_en`, `shows chip suggestion on QUERY_OUT_OF_VOCAB`, `NOT_CHEST_XRAY shows Indonesian message`, `retry button resubmits after TIMEOUT`, `"Analisis Baru" clears image and prompt`, `disclaimer footer always visible`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi. Responsif ≥ 1024 px dan tablet (dua panel menjadi atas-bawah < 1024 px); kontras WCAG AA; fokus keyboard pada modal & chip. Jalankan skill `web-design-guidelines` atas komponen ini.
- [ ] **Step 4:** `npm test; npm run lint; npx tsc --noEmit` → PASS. Uji manual terhadap FastAPI `ENGINE=mock` (`uvicorn app.main:app --port 8000`).
- [ ] **Step 5:** `git commit -m "feat(web): add grounding workspace UI"`

### Task 8 (Should): Slider ambang & toggle heatmap

**Files:**
- Create: `src/components/workspace/{ThresholdSlider,AttentionToggle}.tsx`
- Modify: `ResultPanels.tsx`, `Workspace.test.tsx`

**Interfaces:**
- Consumes: T5 `setThreshold`, T6 `isFindingShown`, `drawOverlay(showAttention)`.

- [ ] **Step 1: Tes gagal:** `moving slider above confidence hides box without new request` (mock client dipanggil 1×), `attention toggle disabled when attention_map is null`.
- [ ] **Step 2–4:** FAIL → implementasi (slider 0.05–0.95 step 0.05, default `threshold_used`) → PASS.
- [ ] **Step 5:** `git commit -m "feat(web): add local confidence threshold slider and attention overlay"`

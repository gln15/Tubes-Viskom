# PRD — ThoraxGround

**Visual grounding anomali rontgen dada (Chest X-Ray) dengan kueri Bahasa Indonesia, berbasis Cross-Modal Intermediate Fusion (DenseNet-121 + DistilBioBERT), untuk Dokter Umum dan Dokter Jaga IGD**

| Atribut | Keterangan |
|---|---|
| Document ID | PRD-THX-001 |
| Versi | **v1.2 — Revisi masukan dosen** (skrining, analisis, ekspor, riwayat, role); menggantikan v1.1 |
| Status | In Review |
| Kelompok | Konpolusi — Sendy Dwi Wijaya, Glen David Hadiono |
| Mata kuliah | Computer Vision (elective) — Final Project, track **Visual Grounding** |
| Target rilis | MVP v1.0, siklus implementasi 2 sprint × 7 hari |
| Tanggal | [DD/MM/YYYY] |

> **Catatan klinis.** ThoraxGround adalah alat bantu skrining/edukasi (Clinical Decision Support), **bukan** alat diagnosis, dan tidak menggantikan pembacaan Dokter Spesialis Radiologi. Proyek ini adalah prototipe akademik, bukan perangkat medis bersertifikat.

---

## 0a. Ringkasan revisi v1.1 → v1.2 (masukan dosen, 21/12/2026)

Masukan dosen: aplikasi kurang berguna bagi dokter karena fiturnya minim. Keputusan tim pada revisi ini **mengganti prinsip zero-retention** v1.1 dengan riwayat tersimpan berbatas waktu.

| # | Masukan / masalah | Perubahan di v1.2 | Bagian |
|---|---|---|---|
| R15 | Dokter harus tahu dulu apa yang dicari; satu kueri per analisis. | **Skrining semua temuan**: 14 kelas sekaligus (`POST /api/v1/screen`), citra di-encode sekali dan frasa diproses dalam satu batch, sehingga latensinya setara satu kueri. | FR-AI-08, FR-WEB-11 |
| R16 | Hasil hanya kotak tanpa penjelasan. | **Deskripsi lokasi** dalam istilah pasien (konvensi PA: kiri citra = kanan pasien) dan **draf analisis** naratif yang bisa diedit dokter. | FR-AI-09, FR-WEB-12 |
| R17 | Hasil tidak bisa dibawa ke rekam medis. | **Ekspor laporan PDF** (citra + tabel temuan + analysis + disclaimer), salin teks, dan PNG. | FR-WEB-13 |
| R18 | DICOM diunggah ulang (≤ 25 MB) di setiap kueri. | **Praproses DICOM → PNG** sekali (`POST /api/v1/preprocess`, lossless, piksel identik); kueri berikutnya mengunggah PNG. | FR-WEB-03 |
| R19 | Ambang tidak konsisten: PRD 0,30, API 0,50, kalibrasi validation 0,70, dan slider klien mengabaikan `prob_no_finding`. | Satu sumber ambang: nilai terkalibrasi di checkpoint (fallback `DEFAULT_THRESHOLD`), dipakai semua endpoint; respons menyertakan kedua ambang dan klien memakai aturan yang sama untuk kotak, daftar, analisis, dan ekspor. | FR-AI-04 |
| R20 | Tidak ada riwayat, log, maupun peran pengguna. | **Riwayat analisis** (citra PNG + hasil, bucket privat, hapus otomatis setelah `RETENTION_DAYS`), **log aktivitas** (masuk, keluar, analisis, ubah akun), dan **role** `doctor`/`superadmin` dengan RLS. | FR-SEC-01–03, FR-AUTH-06, §8.4 |

## 0. Ringkasan revisi v1.0 → v1.1

Revisi ini mempertahankan ide inti v1.0 (grounding Bahasa Indonesia, DenseNet-121 + DistilBioBERT, zero-retention, Next.js + Supabase + FastAPI) dan memperbaiki hal-hal yang berisiko menurunkan nilai atau membuat sistem tidak berjalan.

| # | Masalah di v1.0 | Perubahan di v1.1 | Bagian |
|---|---|---|---|
| R1 | Tidak ada pemetaan ke rubrik dan deliverable mata kuliah (README, laporan 4–8 hlm, presentasi, kontribusi individu). | Ditambah matriks rubrik → fitur/artefak dan daftar deliverable. | §9 |
| R2 | Tidak ada *related work* (bobot rubrik 5%) dan pembeda terhadap solusi yang ada (bobot 15%). | Ditambah perbandingan ≥ 6 karya dan pernyataan orisinalitas. | §2 |
| R3 | Chip "Edema Paru" tidak punya data latih: VinBigData **tidak** memiliki kelas edema maupun pneumonia. | Chip edema diganti "Pembesaran Aorta"; chip pneumonia dipetakan eksplisit ke *consolidation*. | §5.5 |
| R4 | Fakta dataset keliru: hanya 15.000 citra *train* VinBigData yang berlabel; VinBigData tidak punya `patient_id`. | Diperbaiki; split di level `image_id`, NIH di level `Patient ID`. | §6.1, §6.2 |
| R5 | Model hanya mengeluarkan 1 bbox, padahal satu kelas bisa punya beberapa kotak (efusi bilateral, nodul multipel). | Kebijakan target multi-kotak, metrik "hit terhadap GT mana pun", dan batasan yang dinyatakan terbuka. | §6.3, §7.2 |
| R6 | Cabang *confidence* tidak punya data negatif yang terdefinisi. | Konstruksi pasangan negatif (kueri kelas yang tidak ada di citra, citra "No finding"). | §6.3 |
| R7 | Evaluasi tanpa baseline dan ablasi, sehingga angka mIoU tidak bisa ditafsirkan. | 3 baseline + 4 ablasi + metrik deteksi temuan (precision/recall/AUROC) + analisis per kelas/ukuran lesi. | §7 |
| R8 | Normalisasi input ambigu bila memakai bobot CheXNet/TorchXRayVision (beda konvensi dengan ImageNet). | Pilihan bobot dikunci dan normalisasi mengikuti bobot tersebut. | §6.4 |
| R9 | Unggahan 10 MB melewati Next.js di Vercel (batas body fungsi serverless ±4,5 MB). | Browser mengirim langsung ke FastAPI (CORS + JWT); overlay dirender di klien (canvas). | §8.1, §8.5 |
| R10 | Tidak ada penanganan input yang bukan rontgen dada (syarat rubrik: *error handling*). | Ditambah *CXR sanity guard* dan peringatan kueri di luar kosakata. | FR-AI-06, FR-AI-07 |
| R11 | Cloud Run GPU (L4) jadi satu-satunya jalur deploy, padahal kuota akun baru belum tentu ada. | Deploy bertingkat: lokal Docker (Must) → Cloud Run CPU (Must) → Cloud Run GPU (Should). | §8.3 |
| R12 | Verifikasi JWT memakai shared secret; proyek Supabase baru memakai *asymmetric signing keys* (JWKS). | Verifikasi via JWKS, *legacy secret* sebagai fallback. | §8.5, FR-AUTH-04 |
| R13 | Grad-CAM disebut di proposal tetapi hilang di PRD. | Grad-CAM jadi baseline evaluasi; peta atensi cross-attention jadi fitur interpretabilitas (Should). | §7.1, FR-WEB-09 |
| R14 | Dataset di proposal ("Multi-phrase Semantic CXR / NIH") berbeda dari PRD tanpa penjelasan. | Justifikasi perubahan dataset dicatat untuk laporan. | §6.1 |

---

## 1. Glosarium

| Istilah | Definisi dalam proyek |
|---|---|
| CXR | *Chest X-Ray*, citra radiografi toraks 2D (proyeksi PA/AP). |
| Visual grounding | Melokalisasi wilayah (bounding box) pada citra yang dirujuk oleh frasa teks. |
| Intermediate fusion | Fitur citra dan teks diekstraksi encoder masing-masing lalu dipadukan di ruang laten melalui cross-attention, sebelum *head* prediksi. |
| Kueri / prompt | Frasa klinis Bahasa Indonesia dari dokter, mis. "efusi pleura paru kanan". |
| Pasangan negatif | Pasangan (citra, kueri) di mana temuan yang ditanyakan tidak ada di citra; target `has_box = 0`. |
| mIoU | Rata-rata IoU prediksi vs ground truth (GT), dihitung hanya pada pasangan positif. |
| Acc@τ | Persentase pasangan positif dengan IoU ≥ τ (τ = 0,3 dan 0,5). |
| Pointing game | Benar bila titik pusat bbox prediksi jatuh di dalam salah satu bbox GT. |
| STR / SIP | Surat Tanda Registrasi (KKI) / Surat Izin Praktik dokter. |
| Mock registry | Tabel whitelist STR **sintetis** di Supabase untuk simulasi verifikasi. |
| Zero-retention | (v1.1) Citra dan kueri hanya diproses di memori. **Diganti di v1.2** oleh riwayat berbatas waktu: citra PNG (tanpa metadata DICOM) + hasil disimpan `RETENTION_DAYS` hari. |
| WBF | *Weighted Boxes Fusion*, penggabungan kotak dari beberapa anotator menjadi satu konsensus. |

---

## 2. Latar belakang, orisinalitas & related work

### 2.1 Pernyataan masalah

1. **Akses pembacaan cepat di IGD terbatas.** Di IGD RS tipe B/C dan faskes primer, dokter umum sering membaca foto toraks sendiri di luar jam kerja ketika radiolog tidak tersedia secara langsung.
2. **Kelelahan dan temuan terlewat.** *Burnout* radiolog dilaporkan mencapai 48% (Medscape, 2023), dan sebagian anomali paru yang samar terlewat pada interpretasi awal (Delaney et al., 2023; Waite et al., 2023).
3. **Model klasifikasi tidak menunjukkan lokasi.** Model seperti CheXNet memberi label + probabilitas; dokter tidak bisa memverifikasi *di mana* temuan berada (Moor et al., 2023).
4. **Kesenjangan bahasa.** Encoder biomedis dilatih dengan korpus Inggris, sedangkan dokter Indonesia berpikir dan mencatat dalam Bahasa Indonesia.
5. **Kekhawatiran privasi.** Mengunggah citra pasien ke layanan cloud pihak ketiga berisiko bila citra disimpan.

### 2.2 Mengapa visual grounding (bukan alternatif yang lebih sederhana)

| Alternatif | Kekurangan untuk skenario IGD |
|---|---|
| Klasifikasi multi-label | Tidak ada lokasi; dokter tidak bisa memverifikasi secara visual. |
| Klasifikasi + Grad-CAM | Peta panas kasar dan sering menyorot area yang tidak relevan; tidak menerima kueri spesifik seperti "paru kanan bawah". Dipakai sebagai **baseline** (§7.1). |
| Detektor kelas tetap (YOLO/Faster R-CNN) | Menampilkan semua kotak untuk semua kelas sekaligus; dokter tidak bisa bertanya hal spesifik, dan modifier lokasi ("kanan", "atas") tidak dipahami. |
| **Grounding berbasis kueri** | Dokter menanyakan satu kecurigaan klinis dalam bahasanya sendiri; sistem menjawab dengan satu lokasi + skor keyakinan + status "tidak ditemukan". Cocok dengan alur konfirmasi kecurigaan di IGD. |

### 2.3 Related work dan posisi proyek

| Karya | Inti | Keterbatasan relatif terhadap kebutuhan kami |
|---|---|---|
| Wang et al., 2017 — ChestX-ray8 | Dataset 108 rb CXR + 984 bbox; lokalisasi *weakly supervised*. | Bbox hanya untuk evaluasi; tanpa kueri teks. |
| Rajpurkar et al., 2017 — CheXNet | DenseNet-121 untuk 14 patologi; lokalisasi lewat CAM. | Klasifikasi; lokalisasi kasar, tanpa teks. |
| Nguyen et al., 2022 — VinDr-CXR | 18 rb CXR dengan bbox dari radiolog, 14 kelas (basis kompetisi Kaggle VinBigData). | Dataset deteksi kelas tetap, bukan grounding frasa. |
| Boecking et al., 2022 — BioViL & MS-CXR | Vision-language CXR; MS-CXR menyediakan pasangan frasa–bbox. | Bahasa Inggris; MS-CXR butuh akses PhysioNet terkredensial. |
| Bannur et al., 2023 — BioViL-T | Memanfaatkan struktur temporal laporan untuk VLP biomedis. | Fokus pretraining; Bahasa Inggris; berat untuk dilatih ulang. |
| Chen et al., 2023 — MedRPG | Medical phrase grounding dengan region-phrase contrastive alignment. | Bahasa Inggris; tidak menangani "temuan tidak ada". |
| Liu et al., 2023 — Grounding DINO | Open-vocabulary grounding domain umum. | Domain gap besar pada CXR; model berat. |
| Cohen et al., 2022 — TorchXRayVision | Kumpulan bobot pretrained CXR (DenseNet-121) dan loader dataset. | Klasifikasi; kami pakai sebagai sumber bobot visual encoder. |

**Pembeda ThoraxGround** (untuk §1 laporan dan slide presentasi):

1. Kueri **Bahasa Indonesia** bebas + chip klinis, diterjemahkan **offline** (opus-mt-id-en + glosarium medis) tanpa biaya API dan tanpa mengirim teks keluar.
2. Keluaran yang **jujur terhadap ketidakhadiran temuan**: cabang *confidence* yang dilatih dengan pasangan negatif, sehingga sistem bisa menjawab "tidak ditemukan" alih-alih selalu menggambar kotak.
3. Dukungan **modifier lokasi anatomi** ("kanan/kiri", "atas/bawah") melalui *spatial location prompting* saat training.
4. **Zero-retention by design**, dari kode endpoint sampai skema database.
5. Dirancang untuk alur kerja **dokter IGD Indonesia** (verifikasi STR, disclaimer, 3 langkah unggah → tanya → lihat).

---

## 3. Tujuan produk & indikator keberhasilan

Target model adalah **hipotesis awal**. Target dikunci ulang di akhir M1 setelah baseline terukur, dan yang wajib adalah **mengungguli baseline** (§7.1), bukan sekadar mencapai angka absolut.

| Kategori | KPI | Target MVP | Target ideal | Cara ukur |
|---|---|---|---|---|
| Grounding | mIoU (positif, test VinBigData) | ≥ 0,45 **dan** ≥ baseline B1 + 0,10 | ≥ 0,55 | `ml/eval` pada test split |
| Grounding | Acc@0.5 / Acc@0.3 | ≥ 60% / ≥ 75% | ≥ 72% / ≥ 85% | idem |
| Grounding | Pointing game | ≥ 75% | ≥ 85% | idem |
| Deteksi temuan | AUROC `has_box` (positif vs negatif) | ≥ 0,80 | ≥ 0,88 | idem |
| Generalisasi | mIoU pada NIH BBox (eksternal) | dilaporkan (tanpa target) | — | 8 kelas terpetakan |
| Bahasa | Δ mIoU kueri ID-terjemahan vs kueri EN asli | ≤ 0,05 | ≤ 0,02 | 15+ kueri uji per kelas |
| Latensi | P95 `/api/v1/ground` (warm) | ≤ 3,0 s (GPU) / ≤ 6,0 s (CPU) | ≤ 1,8 s (GPU) | load test 50 request |
| Cold start | Hingga `/health` = 200 | ≤ 30 s | ≤ 18 s | request pertama pasca-idle |
| Privasi | File citra/kueri tersimpan | 0 | 0 | audit disk, bucket, DB, log |
| Auth | Verifikasi mock STR | 100% benar pada kasus uji | 100% | pytest kasus valid/invalid/duplikat |

---

## 4. Ruang lingkup

| Prioritas | Fitur | Catatan |
|---|---|---|
| **Must** | Model grounding DenseNet-121 + DistilBioBERT + cross-attention, beserta pipeline data, training, dan evaluasi | Inti nilai rubrik (25% + 10% + 15%). |
| **Must** | Translasi lokal ID→EN (glosarium + opus-mt-id-en) | |
| **Must** | Web app: unggah JPG/PNG, kueri bebas + chip, tampilan side-by-side, skor, unduh PNG, status "tidak ditemukan" | |
| **Must** | FastAPI inference service + Docker, berjalan lokal dan di Cloud Run (CPU) | Syarat aplikasi *runnable*. |
| **Must** | Riwayat analisis berbatas waktu + log aktivitas + audit log teknis (v1.2) | Menggantikan zero-retention v1.1. |
| **Must** | Skrining 14 temuan, deskripsi lokasi, draf analisis, ekspor laporan PDF (v1.2) | Masukan dosen. |
| **Must** | Auth Supabase + verifikasi mock STR + disclaimer | Data STR seluruhnya **sintetis**. |
| **Must** | Error handling input: format, ukuran, file korup, bukan CXR, kueri kosong/terlalu panjang | Syarat rubrik. |
| Should | Cloud Run **GPU** (NVIDIA L4) | Bergantung kuota; fallback ke CPU. |
| Should | Peta atensi (heatmap) cross-attention sebagai overlay opsional | Interpretabilitas. |
| Should | Slider ambang confidence (dirender ulang di klien tanpa inferensi ulang) | |
| Could | Unggah DICOM (.dcm) dengan windowing di memori (pydicom) | Hanya setelah semua Must lolos E2E. |
| Could | Top-k kotak (k ≤ 3) untuk temuan multipel | Lihat batasan §6.3. |
| Won't (v1) | Integrasi PACS/SIMRS/SatuSehat/API KKI resmi; rekam medis per pasien; CT/MRI; proyeksi lateral | Riwayat v1.2 per dokter, bukan per pasien. |

---

## 5. Pengguna & kebutuhan fungsional

### 5.1 Persona utama — Dokter Umum / Dokter Jaga IGD

| Dimensi | Deskripsi |
|---|---|
| Profil | Dokter umum di Indonesia (25–40 th) di RS tipe B/C, RSUD, atau klinik pratama dengan fasilitas rontgen. |
| Konteks | Shift padat; ingin konfirmasi visual cepat terhadap kecurigaan (efusi, pneumotoraks, kardiomegali) sebelum konsul/rujuk. |
| Harapan alur | Maksimal 3 langkah: Unggah → Tanya → Lihat hasil. |
| Kebutuhan | Bahasa Indonesia; perbandingan visual yang jelas; jaminan citra pasien tidak disimpan. |
| Pain points | Menunggu expertise 2–12 jam di luar jam kerja; takut melewatkan lesi halus saat lelah; tidak percaya AI "kotak hitam". |

Pengguna sekunder (dari proposal): residen radiologi dan mahasiswa kedokteran sebagai sarana edukasi.

### 5.2 Alur penggunaan

1. **Registrasi sekali:** nama, email, password, No. STR, No. SIP, RS/klinik, lalu verifikasi pola + mock registry.
2. **Disclaimer:** wajib dicentang setiap sesi workspace.
3. **Input:** unggah CXR (JPG/PNG; DICOM bila Could aktif), lalu pilih chip atau ketik kueri.
4. **Hasil:** panel kiri citra asli, panel kanan citra dengan bbox + label + confidence, istilah terjemahan EN, dan status "tidak ditemukan" bila di bawah ambang.
5. **Selesai:** unduh PNG ke perangkat lokal, lalu "Analisis Baru" mengosongkan state; server sudah tidak menyimpan apa pun.

### 5.3 Disclaimer wajib (teks tampil di aplikasi)

> "ThoraxGround adalah sistem bantu keputusan klinis berbasis kecerdasan buatan yang digunakan semata-mata untuk pendukung visualisasi dan edukasi medis. Hasil lokalisasi dan skor keyakinan BUKAN diagnosis klinis resmi dan TIDAK menggantikan evaluasi Dokter Spesialis Radiologi. Keputusan medis sepenuhnya tanggung jawab dokter pemeriksa. Prototipe akademik — bukan perangkat medis bersertifikat."

UX: modal dengan checkbox "Saya memahami dan menyetujui" sebelum tombol analisis aktif, serta banner ringkas yang tetap terlihat di footer workspace.

### 5.4 Kebutuhan fungsional

**FR-AUTH — Autentikasi & verifikasi dokter**

| ID | Kebutuhan | Prioritas | Kriteria penerimaan |
|---|---|---|---|
| FR-AUTH-01 | Form registrasi | Must | Field: nama, email, password (≥ 8 karakter), No. STR, No. SIP, RS/klinik. Tanpa unggah dokumen. |
| FR-AUTH-02 | Validasi STR (pola + mock registry) | Must | Regex pola STR yang dikonfigurasi (default 16 digit numerik) **dan** ada di `mock_str_registry` dengan `is_active = true` dan `valid_until ≥ today`. Pengecekan dijalankan di server (RPC `security definer` atau route server), bukan di klien. STR yang sudah dipakai akun lain ditolak. Pesan error informatif. |
| FR-AUTH-03 | Login & sesi | Must | Supabase Auth email+password; sesi disimpan di cookie HTTP-only melalui `@supabase/ssr`. |
| FR-AUTH-04 | Proteksi halaman & API | Must | `/workspace` tanpa sesi dialihkan ke `/login`. FastAPI memverifikasi JWT Supabase via **JWKS** (fallback: legacy JWT secret) dan menolak tanpa token dengan 401, serta profil belum terverifikasi dengan 403. |
| FR-AUTH-06 | Role (v1.2) | Must | `doctor_profiles.role ∈ {doctor, superadmin}`. Superadmin: melihat semua riwayat dan log, mengaktifkan/menonaktifkan dokter dan mengubah role lewat RPC `admin_set_doctor` (tidak bisa mengubah akunnya sendiri). Superadmin pertama dipromosikan lewat SQL, tidak lewat aplikasi. |
| FR-AUTH-05 | Header profil & logout | Should | Menampilkan nama, RS, badge "STR Terverifikasi". Logout mencabut sesi dan mengosongkan state citra di browser. |

**FR-WEB — Antarmuka web (Next.js)**

| ID | Kebutuhan | Prioritas | Kriteria penerimaan |
|---|---|---|---|
| FR-WEB-01 | Gerbang disclaimer | Must | Lihat §5.3. |
| FR-WEB-02 | Unggah JPG/PNG | Must | Drag-drop + file picker; ≤ 10 MB; validasi MIME **dan** ekstensi di klien; pratinjau langsung. |
| FR-WEB-03 | Unggah DICOM | Could | ≤ 25 MB; parsing di backend (in-memory); pratinjau PNG dikembalikan. |
| FR-WEB-04 | Kueri bebas Bahasa Indonesia | Must | 3–200 karakter, placeholder contoh; tombol submit nonaktif bila citra/kueri kosong. |
| FR-WEB-05 | Quick-prompt chips | Must | 8 chip (§5.5); klik mengisi kolom kueri. |
| FR-WEB-06 | Side-by-side | Must | Kiri: asli. Kanan: overlay bbox dirender di **canvas klien** dari `bbox_normalized`, dengan label + badge confidence. Status "Tidak ditemukan temuan signifikan" bila `finding_detected = false`. |
| FR-WEB-07 | Unduh PNG & reset | Must | Unduh dari canvas: `thoraxground_result_<timestamp>.png`, dengan teks disclaimer kecil tertanam di gambar. "Analisis Baru" mengosongkan state. |
| FR-WEB-08 | Status server & error | Must | Indikator "server sedang dipanaskan" untuk cold start; pesan per kode error (§8.6); tombol "Coba lagi". |
| FR-WEB-09 | Overlay heatmap atensi | Should | Toggle untuk menampilkan peta atensi 16×16 (di-upsample) dengan transparansi. |
| FR-WEB-10 | Slider ambang confidence | Should | Mengubah tampilan kotak/status secara lokal tanpa request ulang, dengan aturan yang sama dengan API (termasuk `prob_no_finding`); satu ambang untuk kotak, daftar, analisis, dan ekspor. |
| FR-WEB-11 | Skrining semua temuan (v1.2) | Must | Satu tombol; daftar 14 kelas diurutkan menurut keyakinan, temuan di atas ambang bernomor sama dengan kotaknya; klik baris menyorot kotak dan peta atensinya. |
| FR-WEB-12 | Draf analisis (v1.2) | Must | Teks naratif dari hasil (temuan curiga + lokasi, temuan mendekati ambang, kesan); dapat diedit, disalin, dan disimpan ke riwayat. Tidak memakai kata "diagnosis". |
| FR-WEB-13 | Ekspor laporan (v1.2) | Must | Laporan A4 via dialog cetak browser (simpan sebagai PDF): citra + kotak, tabel temuan, analisis, disclaimer lengkap. |
| FR-WEB-14 | Riwayat & admin (v1.2) | Must | `/riwayat`: daftar dan detail analisis tersimpan. `/admin` (superadmin): akun dokter dan log aktivitas dengan filter. |

**FR-AI — Translasi & grounding engine**

| ID | Kebutuhan | Prioritas | Kriteria penerimaan |
|---|---|---|---|
| FR-AI-01 | Translasi lokal ID→EN | Must | Urutan: normalisasi teks → **glosarium medis pre-mapping** (istilah dikunci sebelum MT) → opus-mt-id-en → glosarium post-mapping. Semua berjalan di container, offline. |
| FR-AI-02 | Inferensi dual-encoder + fusion | Must | Sesuai §6.4; keluaran `bbox [x1,y1,x2,y2]` ternormalisasi, `confidence ∈ [0,1]`, dan peta atensi 16×16. |
| FR-AI-03 | Pemetaan koordinat | Must | Bbox dipetakan balik dari ruang letterbox 512 ke piksel asli (membalik padding + skala), diuji unit. |
| FR-AI-04 | Low-confidence | Must | `finding_detected = confidence ≥ threshold ∧ kelas ≠ No finding ∧ prob_no_finding < 0,50`. Default `threshold` = nilai yang dikalibrasi di validation dan disimpan di checkpoint (`calibrated_conf_threshold`), fallback env `DEFAULT_THRESHOLD`/0,50 bila checkpoint tidak memilikinya. bbox tetap dikirim tetapi tidak digambar. |
| FR-AI-05 | Transparansi terjemahan | Should | Respons menyertakan `prompt_translated_en`, ditampilkan di UI. |
| FR-AI-06 | CXR sanity guard | Must | Menolak dengan 422 `NOT_CHEST_XRAY` bila citra jelas bukan CXR: heuristik (mayoritas piksel grayscale, rasio aspek 0,6–1,6, resolusi ≥ 256 px). Could: klasifier kecil CXR vs non-CXR. |
| FR-AI-08 | Skrining (v1.2) | Must | `POST /api/v1/screen`: frasa kanonik 14 kelas (tanpa terjemahan), DenseNet dijalankan sekali, fusion dalam satu batch; hasil identik dengan kueri tunggal berfrasa sama (diuji). |
| FR-AI-09 | Lokasi (v1.2) | Must | `location {side, zone}` dari pusat bbox dengan ambang yang sama dengan frasa training (`box_zone` di `ml/thoraxground/model.py`). |
| FR-AI-07 | Kueri di luar kosakata | Should | Bila terjemahan tidak memuat satu pun istilah temuan yang dikenal glosarium, respons menyertakan `warning: "QUERY_OUT_OF_VOCAB"` dan UI menyarankan chip. |

**FR-SEC — Privasi & audit**

| ID | Kebutuhan | Prioritas | Kriteria penerimaan |
|---|---|---|---|
| FR-SEC-01 | Proses in-memory | Must | Unggahan dibaca ke `bytes`/`np.ndarray`; **dilarang** menulis ke disk, `/tmp`, atau log. `UploadFile` dibaca penuh lalu ditutup; batas ukuran dicek sebelum decode. Satu-satunya penyimpanan adalah riwayat (FR-SEC-03). |
| FR-SEC-02 | Purge pasca-inferensi | Must | Blok `try/finally` menghapus referensi buffer/tensor; `torch.cuda.empty_cache()` hanya bila GPU. |
| FR-SEC-03 | Riwayat berbatas waktu (v1.2) | Must | Setelah analisis sukses, FastAPI (service role) menyimpan citra sebagai PNG grayscale 8-bit (tanpa tag DICOM/EXIF) ke bucket privat `cxr-images/<doctor_id>/<record_id>.png` dan barisnya ke `analysis_records` (kueri, hasil per temuan, ambang). RLS: dokter hanya miliknya, superadmin semua; citra dibuka lewat *signed URL* 10 menit. Dihapus otomatis setelah `RETENTION_DAYS` (default 30). `STORE_HISTORY=false` mengembalikan perilaku zero-retention. |
| FR-SEC-04 | Audit log minimal | Must | `inference_audit_logs`: `doctor_id, request_timestamp, http_status, latency_ms, model_version, input_format, finding_detected`. Tanpa kueri dan tanpa data pasien. |
| FR-SEC-06 | Log aktivitas (v1.2) | Must | `activity_logs`: masuk/keluar (dicatat server web dengan sesi pengguna), analisis (trigger dari `analysis_records`), ubah akun (RPC admin). Superadmin melihat semuanya di `/admin`. |
| FR-SEC-05 | Log aplikasi bersih | Must | Middleware logging hanya mencatat `request_id, path, status, latency`; body request tidak pernah di-log. |

### 5.5 Quick-prompt chips (direvisi — semua punya data latih)

| No | Chip (UI) | Prompt otomatis (ID) | Istilah EN target | Kelas VinBigData | Kelas NIH (eksternal) |
|---|---|---|---|---|---|
| 1 | Efusi Pleura | Deteksi area efusi pleura | pleural effusion | Pleural effusion | Effusion |
| 2 | Kardiomegali | Lokalisasi pembesaran jantung | cardiomegaly | Cardiomegaly | Cardiomegaly |
| 3 | Pneumotoraks | Tunjukkan area pneumotoraks | pneumothorax | Pneumothorax | Pneumothorax |
| 4 | Konsolidasi / Pneumonia | Deteksi konsolidasi paru curiga pneumonia | lung consolidation | Consolidation | Pneumonia (proksi) |
| 5 | Infiltrat | Lokalisasi infiltrat pada lapang paru | pulmonary infiltrate | Infiltration | Infiltrate |
| 6 | Atelektasis | Tunjukkan area atelektasis | atelectasis | Atelectasis | Atelectasis |
| 7 | Nodul / Massa | Deteksi nodul atau massa paru | pulmonary nodule or mass | Nodule/Mass | Nodule, Mass |
| 8 | Pembesaran Aorta | Lokalisasi pembesaran aorta | aortic enlargement | Aortic enlargement | — |

> v1.0 memuat chip "Edema Paru"; chip itu dihapus karena tidak ada kelas edema di VinBigData maupun NIH BBox, sehingga model tidak pernah melihat contohnya. Kelas VinBigData lain (Pleural thickening, Pulmonary fibrosis, ILD, Lung opacity, Calcification) tetap dilatih dan bisa diakses lewat kueri bebas.

### 5.6 User stories

| ID | Story | Kondisi sukses |
|---|---|---|
| US-01 | Sebagai dokter umum, saya ingin mendaftar dengan STR/SIP tanpa unggah berkas. | Akun aktif bila STR lolos pola dan ada di mock registry; ditolak bila tidak. |
| US-02 | Sebagai dokter jaga, saya ingin memakai chip atau kueri Bahasa Indonesia. | Terjemahan EN tampil dan konsisten dengan glosarium. |
| US-03 | Sebagai dokter IGD, saya ingin melihat asli vs hasil berdampingan dengan skor. | Hasil < 3 s (warm GPU); unduh PNG berfungsi. |
| US-04 | Sebagai dokter, saya ingin sistem jujur bila temuan tidak ada. | Citra normal + kueri "pneumotoraks" menghasilkan status "tidak ditemukan", bukan kotak palsu. |
| US-05 | Sebagai dokter, saya ingin membuka kembali analisis sebelumnya tanpa membocorkan data pasien. | Riwayat hanya bisa dibuka pemiliknya dan superadmin (RLS + signed URL); tanpa metadata DICOM; terhapus setelah masa simpan. |
| US-07 | Sebagai superadmin, saya ingin memantau aktivitas dan mengelola akun dokter. | Log masuk/keluar/analisis terlihat; dokter dapat dinonaktifkan dan langsung ditolak API (≤ 60 s cache). |
| US-06 | Sebagai pengguna, saya ingin diberi tahu bila salah unggah (bukan CXR / file rusak). | Pesan error spesifik, bukan crash. |

---

## 6. Data & model

### 6.1 Dataset

| Dataset | Peran | Fakta penting | Lisensi/atribusi |
|---|---|---|---|
| **VinBigData Chest X-ray Abnormalities Detection** (Kaggle), versi PNG resized 512 px | Train / val / test utama | 18.000 citra total, tetapi **hanya 15.000 citra train yang berlabel publik** (3.000 citra test kompetisi tidak punya label). 14 kelas + "No finding" (~70% citra). Tiap citra train dianotasi **3 radiolog independen** (dari pool 17). Tidak ada `patient_id`. | Ikuti aturan kompetisi Kaggle (non-komersial/akademik); sitasi Nguyen et al., 2022 (VinDr-CXR). |
| **NIH ChestX-ray8** — `BBox_List_2017.csv` | Uji eksternal (tanpa training) | 984 bbox pada 880 citra, 8 kelas; `Patient ID` tersedia di `Data_Entry_2017.csv`. | Sitasi Wang et al., 2017; ikuti ketentuan NIH Clinical Center. |

**Justifikasi perubahan dari proposal (untuk laporan):** proposal menyebut "Multi-phrase Semantic CXR" dan NIH ChestX-ray14. MS-CXR/MIMIC-CXR membutuhkan kredensial PhysioNet (pelatihan CITI) yang tidak realistis dalam timeline; NIH hanya punya 984 bbox, terlalu sedikit untuk training. VinBigData menyediakan ±36 rb kotak beranotasi radiolog yang bisa diunduh langsung, sementara NIH tetap dipakai sebagai uji generalisasi lintas rumah sakit.

### 6.2 Preprocessing & split

1. **Konsensus anotasi:** gabungkan kotak 3 radiolog per (citra, kelas) dengan **WBF** (`ensemble-boxes`, IoU thr 0,4; kotak yang hanya disetujui 1 dari 3 radiolog dibuang; ambang ini dilaporkan di laporan). "No finding" disimpan sebagai citra negatif.
2. **Split:** 70/15/15 di level `image_id` (VinBigData tidak punya ID pasien), terstratifikasi multi-label (`iterative-stratification` / `MultilabelStratifiedKFold`). **Seed tetap**, file split disimpan di `ml/data/splits/*.csv` dan di-commit.
3. **Resize:** letterbox ke 512×512 (rasio aspek dijaga), dan koordinat bbox ditransformasi dengan matriks yang sama lalu dinormalisasi ke [0,1] `xyxy`.
4. **Normalisasi:** mengikuti bobot visual yang dipilih (§6.4). Jangan mencampur konvensi.
5. **Augmentasi aman (train saja, `albumentations` dengan `BboxParams`):** brightness/contrast ±10%, CLAHE ringan, affine scale/shift ±5%, rotasi ±5°. **Horizontal flip dilarang** untuk seluruh sampel (anatomi asimetris dan prompt lateralitas).
6. **Kebocoran data:** sebelum training, cek hash perceptual (pHash) untuk duplikat lintas split; laporkan jumlahnya.

### 6.3 Konstruksi pasangan (citra, frasa, bbox)

- **Positif:** untuk setiap (citra, kelas) dengan ≥ 1 kotak konsensus, ambil frasa acak dari 5–8 template + sinonim per kelas (`ml/data/phrases.yaml`).
- **Modifier lokasi (p = 0,5):** bila semua kotak kelas itu berada di satu sisi, tambahkan "right/left lung" berdasarkan `x_center` (konvensi PA/AP: sisi kiri gambar = paru **kanan** pasien; `x_c < 0,45` → right, `x_c > 0,55` → left), serta "upper/lower zone" berdasarkan `y_center` (< 0,4 / > 0,6).
- **Kebijakan multi-kotak (keterbatasan model 1-bbox):**
  - Bila kueri memuat modifier lokasi, target = kotak yang sesuai sisi/zona itu.
  - Bila tidak, target = **kotak terbesar** (default), sedangkan semua kotak kelas itu disimpan sebagai `gt_boxes` untuk evaluasi.
  - Kardiomegali dan pembesaran aorta praktis selalu 1 kotak.
  - Keterbatasan ini dilaporkan; top-k adalah Could.
- **Negatif (rasio positif:negatif ≈ 1:1):** (a) citra "No finding" + frasa kelas acak; (b) citra abnormal + frasa kelas yang **tidak ada** di citra itu. Target `has_box = 0`, dan loss bbox di-mask.

### 6.4 Arsitektur model

```mermaid
flowchart LR
  I[CXR 512x512] --> V[DenseNet-121<br/>features.norm5<br/>B x 1024 x 16 x 16]
  V --> P[Conv1x1 -> 512 + GroupNorm<br/>+ 2D sin-cos PosEnc<br/>256 token visual]
  Q[Kueri ID] --> T[Glosarium + opus-mt-id-en<br/>-> kueri EN]
  T --> E[DistilBioBERT<br/>B x L x 768, L<=64]
  E --> PT[Linear 768->512 + LayerNorm]
  P -->|Query| X[2x Cross-Attention 8 head<br/>+ residual + FFN]
  PT -->|Key/Value| X
  X --> R[Reshape B x 512 x 16 x 16<br/>+ Conv3x3 aggregator]
  R --> H1[MLP -> sigmoid bbox xyxy]
  R --> H2[MLP -> logit has_box]
  X --> AM[Peta atensi 16x16<br/>untuk overlay]
```

| Komponen | Pilihan default | Catatan |
|---|---|---|
| Visual encoder | `torchxrayvision` `densenet121-res224-all` | Bobot CXR terbuka (pengganti "CheXNet weights" yang tidak dirilis resmi). Input **1 kanal**, skala [-1024, 1024]: ikuti `xrv.datasets.normalize`. Alternatif (ablasi A4): `torchvision` DenseNet-121 ImageNet, 3 kanal, mean/std ImageNet. |
| Text encoder | `nlpie/distil-biobert` (HF) | Max length 64. Alternatif riset: `microsoft/BiomedVLP-CXR-BERT-specialized`. |
| Translator | `Helsinki-NLP/opus-mt-id-en` (MarianMT) | Dimuat sekali saat startup. |
| Ruang bersama | D = 512 | |
| Konvensi bbox | `xyxy` ternormalisasi [0,1]; sigmoid + koreksi agar `x2 ≥ x1`, `y2 ≥ y1` | Prediksi `(cx, cy, w, h)` lalu dikonversi; ini menjamin validitas kotak. |

Validitas kotak lebih aman dijamin dengan memprediksi `(cx, cy, w, h)` lewat sigmoid lalu mengonversinya ke `xyxy`, daripada memprediksi `xyxy` langsung.

### 6.5 Training

- **Fase 1 (3–5 epoch):** freeze kedua backbone; latih proyeksi, fusion, dan head; AdamW lr 1e-4.
- **Fase 2 (10–15 epoch):** unfreeze `denseblock4` + 2 layer terakhir DistilBioBERT; lr backbone 1e-5, head 5e-5; cosine schedule + warmup 1 epoch.
- AMP, gradient clipping 1.0, early stopping pada **mIoU validation**, dan seed tetap.
- **Loss:**
  `L = has_box · (5.0 · SmoothL1(b̂, b) + 2.0 · (1 − GIoU(b̂, b))) + 1.0 · BCEWithLogits(p̂, has_box)`
- **Kalibrasi ambang:** pilih `threshold` yang memaksimalkan F1 `has_box` di validation, lalu simpan di `model_config.json` (dipakai API).
- **Tracking:** W&B atau MLflow (opsional), dan **wajib** menyimpan `metrics.json` + `config.yaml` per run di `ml/runs/<run_id>/` (checkpoint tidak di-commit).
- **Lingkungan:** Google Colab/Kaggle GPU, sesuai pengalaman tim di tugas eksplorasi CNN sebelumnya; kode inti tetap berupa modul `.py` yang diimpor notebook agar reproducible.

---

## 7. Evaluasi (bobot rubrik 15%)

### 7.1 Baseline (wajib dilaporkan)

| ID | Baseline | Tujuan |
|---|---|---|
| B0 | **Prior box:** kotak rata-rata per kelas dari train set (abaikan citra) | Batas bawah; membuktikan model benar-benar melihat citra. |
| B1 | **Grad-CAM:** classifier DenseNet-121 (bobot sama) + Grad-CAM, di-threshold menjadi bbox | Pendekatan yang disebut di proposal dan pembanding "klasifikasi + heatmap". |
| B2 | Model kami **tanpa teks** (query = nama kelas one-hot, late fusion) | Mengukur kontribusi encoder teks + fusion. |

### 7.2 Metrik & protokol

- **Grounding** (pasangan positif): mIoU, Acc@0.3, Acc@0.5, pointing game. IoU dihitung terhadap **GT mana pun** dari kelas itu (max IoU), dan protokol ini dinyatakan eksplisit di laporan.
- **Deteksi temuan** (positif + negatif): precision, recall, F1 pada threshold terpilih, AUROC, serta *false-box rate* pada citra "No finding".
- **Breakdown:** per kelas; per ukuran lesi (kecil < 1%, sedang 1–10%, besar > 10% luas citra); dengan vs tanpa modifier lokasi.
- **Robustness bahasa:** 15+ kueri ID per kelas (dibuat tim, tidak dipakai saat training) dibandingkan dengan frasa EN aslinya.
- **Eksternal:** NIH BBox pada 8 kelas yang terpetakan (§5.5), zero-shot.
- **Sistem:** latensi P50/P95 (warm/cold), dan memori puncak.
- **Kualitatif:** galeri ≥ 6 sukses dan ≥ 6 gagal (lesi kecil, efusi bilateral, prompt ambigu, citra AP portable), masing-masing dengan analisis penyebab.
- **Signifikansi:** interval kepercayaan bootstrap 95% (1.000 resample) untuk mIoU dan Acc@0.5.

### 7.3 Ablasi

| ID | Ablasi | Pertanyaan |
|---|---|---|
| A1 | Intermediate fusion vs late fusion (pool lalu concat) | Apakah mempertahankan grid spasial penting? |
| A2 | Dengan vs tanpa spatial location prompting | Apakah model memahami "kanan/kiri"? |
| A3 | Dengan vs tanpa pasangan negatif | Dampak terhadap false-box rate. |
| A4 | Bobot TorchXRayVision vs ImageNet | Nilai pretraining domain CXR. |

---

## 8. Arsitektur sistem & API

### 8.1 Arsitektur end-to-end

```mermaid
flowchart LR
  subgraph Browser
    UI[Next.js App Router UI<br/>canvas overlay]
  end
  subgraph Vercel
    NX[Next.js server<br/>halaman, auth SSR]
  end
  subgraph Supabase
    AU[Auth JWT / JWKS]
    DB[(Postgres + RLS<br/>mock_str_registry<br/>doctor_profiles<br/>inference_audit_logs)]
  end
  subgraph GCP
    CR[Cloud Run<br/>FastAPI + PyTorch<br/>CPU / GPU L4]
    AR[Artifact Registry]
    SM[Secret Manager]
  end
  UI <--> NX
  NX <--> AU
  NX <--> DB
  UI -- "multipart (citra + kueri)<br/>Bearer JWT, langsung" --> CR
  CR -- "verifikasi JWKS" --> AU
  CR -- "insert audit (service role)" --> DB
  AR --> CR
  SM --> CR
```

Citra **tidak** melewati server Next.js: browser mengirim langsung ke Cloud Run. Ini menghindari batas body Vercel (±4,5 MB) dan mengurangi jumlah pihak yang menyentuh data pasien.

### 8.2 Sequence inferensi

```mermaid
sequenceDiagram
  actor D as Dokter
  participant W as Web (browser)
  participant S as Supabase
  participant A as FastAPI (Cloud Run)
  D->>W: Login
  W->>S: signInWithPassword
  S-->>W: session (JWT)
  D->>W: Setujui disclaimer, unggah CXR, isi kueri
  W->>W: Validasi klien (MIME, ukuran, panjang kueri)
  W->>A: POST /api/v1/ground (Bearer JWT)
  A->>S: Ambil JWKS (di-cache) & cek doctor_profiles.verified
  A->>A: Decode in-memory, CXR guard, letterbox
  A->>A: Glosarium + MT, forward pass, map bbox
  A->>S: INSERT inference_audit_logs (metadata saja)
  A-->>W: JSON bbox, confidence, terjemahan, atensi
  A->>A: finally: del buffer & tensor
  W->>D: Side-by-side + unduh PNG (canvas)
```

### 8.3 Deploy bertingkat

| Tingkat | Target | Prioritas | Catatan |
|---|---|---|---|
| T0 | `docker compose up` lokal (API + web) | Must | Jalur demo cadangan bila cloud bermasalah saat presentasi. |
| T1 | Cloud Run **CPU** (4 vCPU, 8–16 GB RAM) | Must | Tanpa kuota GPU; target latensi ≤ 6 s. Bisa diekspor ke ONNX untuk percepatan. |
| T2 | Cloud Run **GPU** NVIDIA L4 | Should | Ajukan/cek kuota di hari ke-1. Region sesuai ketersediaan L4 (mis. `us-central1`, `europe-west4`; `asia-southeast1` belum tentu tersedia). |

Strategi image: Dockerfile multi-stage; bobot model (DenseNet, DistilBioBERT, opus-mt, checkpoint) **dipanggang** ke image agar cold start tidak mengunduh dari HF; `min-instances = 0` di luar demo dan `1` saat demo; startup probe pada `/health`. Frontend di Vercel Hobby. Secret (`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, opsional `SUPABASE_JWT_SECRET`) disimpan di Secret Manager, tidak pernah di Git atau Dockerfile. **Waspadai biaya**: pasang budget alert GCP dan matikan GPU setelah demo.

### 8.4 Skema database (Supabase)

```mermaid
erDiagram
  mock_str_registry ||--o| doctor_profiles : "str_number"
  doctor_profiles ||--o{ inference_audit_logs : "doctor_id"
  mock_str_registry {
    char16 str_number PK
    text registered_name
    text qualification
    bool is_active
    date valid_until
  }
  doctor_profiles {
    uuid user_id PK "FK auth.users"
    text full_name
    char16 str_number UK
    text sip_number
    text hospital_clinic
    text verification_status
    timestamptz verified_at
  }
  inference_audit_logs {
    bigint log_id PK
    uuid doctor_id FK
    timestamptz request_timestamp
    int http_status
    int latency_ms
    text model_version
    text input_format
    bool finding_detected
  }
```

| Tabel | RLS |
|---|---|
| `mock_str_registry` | RLS aktif, **tanpa** policy SELECT untuk `anon`/`authenticated`; diakses hanya lewat fungsi `verify_str(str text)` `security definer` yang mengembalikan boolean. Seed **sintetis** (bukan STR dokter asli). |
| `doctor_profiles` | SELECT/UPDATE hanya `auth.uid() = user_id`; INSERT lewat fungsi registrasi terverifikasi. |
| `inference_audit_logs` | INSERT hanya service role (FastAPI); dokter SELECT baris miliknya, superadmin semua (v1.2). |
| `doctor_profiles.role` (v1.2) | `doctor` (default) atau `superadmin`; diubah hanya lewat RPC `admin_set_doctor` (superadmin, bukan akun sendiri). |
| `analysis_records` (v1.2) | `record_id, doctor_id, created_at, kind (ground/screen), prompt, prompt_en, image_path, image_width/height, input_format, model_version, threshold_used, prob_nofind_threshold_used, finding_detected, findings jsonb, notes`. INSERT hanya service role; SELECT pemilik atau superadmin; pemilik hanya boleh UPDATE `notes`. |
| `activity_logs` (v1.2) | `user_id, event (login/logout/analysis/admin_update), created_at, detail jsonb`. Pengguna INSERT login/logout miliknya; `analysis` dari trigger, `admin_update` dari RPC. SELECT pemilik atau superadmin. |
| Storage `cxr-images` (v1.2) | Bucket privat, hanya `image/png`; baca bila folder = `auth.uid()` atau superadmin; tulis hanya service role. |

Migrasi SQL disimpan di `supabase/migrations/` dan seed di `supabase/seed.sql`.

### 8.5 Kontrak API (FastAPI)

| Endpoint | Auth | Input | Output |
|---|---|---|---|
| `GET /health` | Publik | — | `{status, cuda_available, model_version, warm}` |
| `POST /api/v1/ground` | Bearer JWT Supabase | `multipart/form-data`: `image` (JPG/PNG ≤ 10 MB; DCM ≤ 25 MB bila aktif), `prompt` (3–200 char), `confidence_threshold` (float opsional), `return_image` (bool, default `false`), `return_attention` (bool, default `true`) | JSON di bawah |
| `POST /api/v1/screen` (v1.2) | Bearer JWT Supabase | `image`, `confidence_threshold` (opsional) | `{threshold_used, prob_nofind_threshold_used, image_size, input_format, findings[14], record_id, …}` |
| `POST /api/v1/preprocess` (v1.2) | Bearer JWT Supabase | `image` (DICOM/JPG/PNG) | `image/png` grayscale 8-bit lossless |

Sejak v1.2 respons `ground`/`screen` juga memuat `location {side, zone}`, `prob_nofind_threshold_used`, `record_id`, dan `retention_policy` (`stored` atau `zero_retention_purged`). Kontrak lengkap: `docs/api/openapi.json`.

Contoh respons 200:

```json
{
  "status": "success",
  "request_id": "b6f1c2e0-...",
  "model_version": "thoraxground-dn121-dbiobert-v1.0",
  "prompt_original_id": "efusi pleura di paru kanan",
  "prompt_translated_en": "pleural effusion in right lung",
  "finding_detected": true,
  "confidence_score": 0.842,
  "threshold_used": 0.30,
  "bbox_normalized": [0.184, 0.562, 0.448, 0.835],
  "bbox_pixels": [188, 575, 459, 855],
  "image_size": [1024, 1024],
  "attention_map": [[0.01, 0.02, "...16x16..."]],
  "grounded_image_base64": null,
  "warnings": [],
  "inference_time_ms": 1140,
  "retention_policy": "zero_retention_purged"
}
```

`openapi.json` hasil generate FastAPI di-commit ke `docs/api/` dan menjadi sumber kebenaran kontrak bagi frontend; mock server di frontend mengikuti skema ini.

### 8.6 Kode error

| HTTP | `error_code` | Penyebab | Penanganan UI |
|---|---|---|---|
| 400 | `INVALID_PROMPT` | Kueri kosong / < 3 / > 200 karakter | Pesan inline di kolom kueri |
| 401 | `UNAUTHORIZED` | JWT hilang, kedaluwarsa, atau signature tidak valid | Refresh sesi, lalu arahkan ke login |
| 403 | `UNVERIFIED_DOCTOR` | Profil STR belum terverifikasi | Notifikasi status akun |
| 413 | `PAYLOAD_TOO_LARGE` | File melebihi batas | Peringatan ukuran |
| 415 | `UNSUPPORTED_MEDIA` | Magic bytes bukan JPG/PNG/DICOM, atau file korup | Daftar format yang didukung |
| 422 | `NOT_CHEST_XRAY` | Gagal CXR sanity guard | "Gambar tampaknya bukan rontgen dada PA/AP" |
| 422 | `UNPROCESSABLE_ENTITY` | Field multipart tidak lengkap | Pesan kesalahan request |
| 429 | `RATE_LIMITED` | > 20 req/menit per dokter | Tunggu dan coba lagi |
| 500 / 504 | `INFERENCE_ERROR` / `TIMEOUT` | Error runtime atau cold start > 60 s | Tombol "Coba lagi" + indikator pemanasan |

Format error seragam: `{"status": "error", "error_code": "...", "message": "<Bahasa Indonesia>", "request_id": "..."}`.

### 8.7 Persyaratan non-fungsional

| ID | Kategori | Spesifikasi |
|---|---|---|
| NFR-PERF-01 | Latensi | P95 ≤ 3,0 s (GPU warm) / ≤ 6,0 s (CPU warm), termasuk JWT, MT, dan forward pass. |
| NFR-PERF-02 | Cold start | ≤ 30 s hingga `/health` = 200. |
| NFR-PERF-03 | Konkurensi | Concurrency Cloud Run dibatasi (mis. 4) dengan `torch.inference_mode()`; tanpa OOM pada 5 request simultan. |
| NFR-SEC-01 | Transport | HTTPS end-to-end. |
| NFR-SEC-02 | API | CORS hanya untuk domain web resmi + `localhost` saat dev; rate limit per `doctor_id`; validasi magic bytes; batas ukuran dicek sebelum decode. |
| NFR-PRIV-01 | Privasi (v1.2) | 0 citra/kueri di disk lokal, log, atau Cloud Logging; citra hanya di bucket privat sebagai PNG tanpa metadata, terhapus setelah `RETENTION_DAYS`. |
| NFR-REL-01 | Ketersediaan demo | Liveness + startup probe; jalur T0 lokal siap sebagai cadangan. |
| NFR-UX-01 | Usabilitas | Responsif ≥ 1024 px dan tablet; tema gelap/netral untuk citra monokrom; seluruh teks UI dalam Bahasa Indonesia; kontras WCAG AA. |
| NFR-REPRO-01 | Reproduksibilitas | Seed tetap, split di-commit, `requirements.txt`/`pyproject` terkunci, dan satu perintah untuk evaluasi ulang dari checkpoint. |

---

## 9. Pemetaan ke rubrik & deliverable mata kuliah

### 9.1 Matriks rubrik

| Kriteria (bobot) | Bukti yang harus ada di proyek |
|---|---|
| Orisinalitas & definisi masalah (15%) | §2.1–2.3: persona IGD Indonesia, kueri Bahasa Indonesia, "tidak ditemukan", zero-retention, dan alasan memilih grounding. |
| Related work (5%) | §2.3: ≥ 6 karya dibandingkan, dan posisi proyek dinyatakan. |
| Pendekatan teknis & model (25%) | §6.4–6.5: adaptasi backbone, fusion, pasangan negatif, kalibrasi threshold, penanganan edge case (FR-AI-04/06/07). |
| Dataset & preprocessing (10%) | §6.1–6.3: WBF, split stratified, cek duplikat, augmentasi aman, protokol frasa terdokumentasi. |
| Pengembangan aplikasi (15%) | §5.4, §8: web + API berjalan, near real-time, dan error handling lengkap. |
| Evaluasi & analisis (15%) | §7: baseline, ablasi, metrik, breakdown, CI bootstrap, galeri sukses/gagal. |
| Laporan & dokumentasi (10%) | README, `.env.example`, environment file, LICENSE + `THIRD_PARTY_NOTICES.md`, komentar asal kode adaptasi. |
| Presentasi & demo (5%) | Skrip demo 8 menit, demo live + rekaman cadangan, jalur T0 lokal. |

### 9.2 Deliverable

| Deliverable | Isi minimum |
|---|---|
| Repo kode | Struktur pada `AGENTS.md`; README (setup, run, eval, deploy); `requirements.txt`/`pyproject.toml` dan `package.json` terkunci; `.env.example`; LICENSE; atribusi model/dataset; kode adaptasi diberi komentar `# Adapted from: <URL> (<lisensi>)`. |
| Laporan teknis (4–8 halaman, PDF) | Background, related work, method, dataset, experiments/results, discussion (termasuk keterbatasan §6.3 dan etika), conclusion, **kontribusi individu** tiap anggota. |
| Presentasi (8 menit + 5 menit tanya jawab) | Masalah → solusi → arsitektur → hasil vs baseline → demo live → keterbatasan. |
| Pernyataan kontribusi individu | Per anggota, sesuai pembagian di §10.3. |

---

## 10. Rencana implementasi 2 sprint

### 10.1 Gantt

```mermaid
gantt
  dateFormat  YYYY-MM-DD
  axisFormat  H%d
  title ThoraxGround MVP - 14 hari (ganti tanggal mulai)
  section Data & Model
  Unduh data, WBF, split, phrase gen     :d1, 2026-01-01, 3d
  Baseline B0/B1 + forward pass model    :d2, after d1, 2d
  Training fase 1-2 + kalibrasi          :d3, after d2, 4d
  Evaluasi, ablasi, galeri               :d4, after d3, 3d
  section Backend
  Kontrak OpenAPI + mock endpoint        :b1, 2026-01-01, 2d
  FastAPI nyata + MT + guard + tes       :b2, after b1, 5d
  Docker + Cloud Run CPU (GPU bila kuota):b3, after b2, 3d
  section Web & Auth
  Supabase skema, RLS, seed, auth        :w1, 2026-01-01, 3d
  Workspace UI vs mock API               :w2, after w1, 4d
  Integrasi API nyata + polish UX        :w3, after w2, 4d
  section Rilis
  E2E, audit zero-retention, load test   :r1, 2026-01-11, 2d
  README, laporan, slide, latihan demo   :r2, 2026-01-12, 3d
```

### 10.2 Milestone & quality gate

| Milestone | Hari | Deliverable | Gate |
|---|---|---|---|
| M1 — Fondasi | 7 | Repo + OpenAPI terkunci; split + WBF + phrase generator; forward pass tanpa error dimensi; baseline B0/B1 terukur; web terhubung Supabase + mock API. | Registrasi STR valid/invalid benar; workspace menampilkan bbox dummy; angka B0/B1 tercatat; **target §3 dikunci ulang**. |
| M2 — Model & API nyata | 11 | Checkpoint terbaik (> B1 pada mIoU val); API dengan MT, guard, audit; image Docker di Cloud Run (CPU, GPU bila ada). | `/api/v1/ground` di cloud merespons sesuai NFR-PERF-01 dengan JWT aktif. |
| M3 — Rilis | 14 | Integrasi penuh; E2E + audit privasi + load test; evaluasi lengkap §7; README, laporan, slide. | Semua skenario E2E lolos; audit 0 file; demo lancar dari cloud **dan** lokal. |

### 10.3 Pembagian peran (isi nama PIC)

| Area | PIC | Cakupan |
|---|---|---|
| ML (data, model, evaluasi) | [Nama] | §6, §7, `ml/` |
| Aplikasi (web, auth, API, deploy) | [Nama] | §5, §8, `apps/`, `services/`, `supabase/` |
| Bersama | Keduanya | Laporan, slide, demo, review kode silang |

---

## 11. Pengujian & risiko

### 11.1 QA

| Lapisan | Cakupan | Alat |
|---|---|---|
| Unit (Python) | Regex STR, glosarium + MT (15 kueri deterministik), letterbox ↔ inverse mapping bbox, IoU/GIoU/pointing, validasi magic bytes/ukuran, CXR guard | `pytest` |
| Unit (Web) | Validasi form, state machine workspace, rendering canvas | Vitest + Testing Library |
| Model gate | Metrik §7 pada test split + NIH | `python -m ml.eval` |
| E2E | Register valid/invalid → login → disclaimer → unggah → chip & kueri bebas → hasil → unduh → logout; file non-CXR; file `.png` palsu | Playwright |
| Keamanan & privasi | Tanpa JWT (401), unverified (403), file palsu (415), inspeksi `/tmp` container, tabel DB, Cloud Logging | `pytest` + `curl` + skrip audit |
| Beban | 50 request, 5 konkuren; P50/P95 | `locust` atau `hey` |

### 11.2 Register risiko

| ID | Risiko | Dampak | Prob. | Mitigasi |
|---|---|---|---|---|
| RSK-01 | Cold start > 30 s | Tinggi | Sedang | Bobot dipanggang ke image, CPU boost, `min-instances=1` saat demo, indikator pemanasan. |
| RSK-02 | Terjemahan meleset untuk istilah medis | Tinggi | Sedang | Glosarium pre+post mapping, chip terkurasi, terjemahan ditampilkan, uji 15 kueri. |
| RSK-03 | Model tidak mengungguli baseline | Tinggi | Sedang | Training dimulai hari ke-3, bobot TorchXRayVision, GIoU, pasangan negatif; fallback: laporkan hasil jujur + analisis kegagalan (rubrik menilai kualitas analisis). |
| RSK-04 | Kuota GPU L4 tidak tersedia | Sedang | Sedang | Deploy bertingkat T1 CPU (Must); ONNX opsional. |
| RSK-05 | False positive pada citra normal | Sedang | Sedang | Pasangan negatif, threshold terkalibrasi, metrik false-box rate. |
| RSK-06 | Multi-instance (efusi bilateral, nodul multipel) | Sedang | Tinggi | Kebijakan §6.3, eval any-GT, top-k sebagai Could, dilaporkan sebagai keterbatasan. |
| RSK-07 | Biaya GCP membengkak | Sedang | Rendah | Budget alert, `min-instances=0` di luar demo, GPU dimatikan setelah demo. |
| RSK-08 | Demo gagal karena jaringan/cloud | Tinggi | Rendah | Jalur T0 lokal + video rekaman cadangan. |
| RSK-09 | Kekhawatiran etis (alat medis) | Sedang | Rendah | Disclaimer di UI dan PNG ekspor; data STR sintetis; dinyatakan prototipe akademik. |
| RSK-10 | DICOM memakan waktu | Rendah | Sedang | Tetap Could; dikerjakan hanya setelah semua Must lolos E2E. |

---

## 12. Referensi

- Bannur, S. et al. (2023). Learning to exploit temporal structure for biomedical vision-language processing. *CVPR*.
- Boecking, B. et al. (2022). Making the most of text semantics to improve biomedical vision–language processing. *ECCV*.
- Chen, Z. et al. (2023). Medical phrase grounding with region-phrase context contrastive alignment. *MICCAI*.
- Cohen, J. P. et al. (2022). TorchXRayVision: A library of chest X-ray datasets and models. *MIDL*.
- Delaney, H. et al. (2023). Diagnostic discrepancies and missed findings in emergency chest radiography. *JACR*, 20(6).
- Huang, G. et al. (2017). Densely connected convolutional networks. *CVPR*.
- Liu, S. et al. (2023). Grounding DINO: Marrying DINO with grounded pre-training for open-set object detection. *arXiv:2303.05499*.
- Medscape (2023). Radiologist Lifestyle, Happiness & Burnout Report 2023.
- Moor, M. et al. (2023). Foundation models for generalist medical artificial intelligence. *Nature*, 616.
- Nguyen, H. Q. et al. (2022). VinDr-CXR: An open dataset of chest X-rays with radiologist's annotations. *Scientific Data*, 9.
- Rajpurkar, P. et al. (2017). CheXNet: Radiologist-level pneumonia detection on chest X-rays with deep learning. *arXiv:1711.05225*.
- Rezatofighi, H. et al. (2019). Generalized intersection over union. *CVPR*.
- Rohanian, O. et al. (2023). On the effectiveness of compact biomedical transformers. *Bioinformatics*, 39(3).
- Selvaraju, R. R. et al. (2017). Grad-CAM: Visual explanations from deep networks via gradient-based localization. *ICCV*.
- Solovyev, R. et al. (2021). Weighted boxes fusion: Ensembling boxes from different object detection models. *Image and Vision Computing*, 107.
- Tiedemann, J. & Thottingal, S. (2020). OPUS-MT — Building open translation services for the world. *EAMT*.
- Waite, S. et al. (2023). Cognitive and perceptual errors in radiology. *RadioGraphics*, 43(4).
- Wang, X. et al. (2017). ChestX-ray8: Hospital-scale chest X-ray database and benchmarks. *CVPR*.

> Verifikasi ulang detail bibliografi (halaman, volume) sebelum dimasukkan ke laporan final.

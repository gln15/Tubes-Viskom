// PRD §5.3, verbatim.
export const DISCLAIMER_TEXT =
  "ThoraxGround adalah sistem bantu keputusan klinis berbasis kecerdasan buatan yang digunakan semata-mata untuk pendukung visualisasi dan edukasi medis. Hasil lokalisasi dan skor keyakinan BUKAN diagnosis klinis resmi dan TIDAK menggantikan evaluasi Dokter Spesialis Radiologi. Keputusan medis sepenuhnya tanggung jawab dokter pemeriksa. Prototipe akademik — bukan perangkat medis bersertifikat.";

export const DISCLAIMER_SHORT = "Bukan diagnosis klinis — alat bantu visualisasi & edukasi.";

// PRD §5.5: every chip has training data.
export const CHIPS: ReadonlyArray<{ label: string; prompt: string }> = [
  { label: "Efusi Pleura", prompt: "Deteksi area efusi pleura" },
  { label: "Kardiomegali", prompt: "Lokalisasi pembesaran jantung" },
  { label: "Pneumotoraks", prompt: "Tunjukkan area pneumotoraks" },
  { label: "Konsolidasi / Pneumonia", prompt: "Deteksi konsolidasi paru curiga pneumonia" },
  { label: "Infiltrat", prompt: "Lokalisasi infiltrat pada lapang paru" },
  { label: "Atelektasis", prompt: "Tunjukkan area atelektasis" },
  { label: "Nodul / Massa", prompt: "Deteksi nodul atau massa paru" },
  { label: "Pembesaran Aorta", prompt: "Lokalisasi pembesaran aorta" },
];

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
export const MAX_DICOM_BYTES = 25 * 1024 * 1024;
export const PROMPT_MIN = 3;
export const PROMPT_MAX = 200;

// Indonesian names of the model's classes (ml/thoraxground/model.py ID2CLASS), by class id.
export const CLASS_LABELS: readonly string[] = [
  "Pembesaran aorta",
  "Atelektasis",
  "Kalsifikasi",
  "Kardiomegali",
  "Konsolidasi",
  "Penyakit paru interstisial",
  "Infiltrat",
  "Opasitas paru",
  "Nodul/massa",
  "Lesi lain",
  "Efusi pleura",
  "Penebalan pleura",
  "Pneumotoraks",
  "Fibrosis paru",
  "Tidak ada temuan",
];

// A finding this far below the threshold is listed as "mendekati ambang" in the analysis.
export const BORDERLINE_MARGIN = 0.15;

// Must match RETENTION_DAYS of the inference API (services/inference/app/config.py).
export const RETENTION_DAYS = 30;

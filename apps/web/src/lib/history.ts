import type { StoredFinding } from "./analysis";

export type HistoryRecord = {
  record_id: string;
  created_at: string;
  kind: "ground" | "screen";
  prompt: string | null;
  prompt_en: string | null;
  image_path: string;
  image_width: number;
  image_height: number;
  input_format: string;
  model_version: string;
  threshold_used: number;
  prob_nofind_threshold_used: number;
  finding_detected: boolean;
  findings: StoredFinding[];
  notes: string | null;
  doctor_profiles: { full_name: string } | null;
};

export const HISTORY_BUCKET = "cxr-images";
export const SIGNED_URL_TTL_S = 600;

const DATE = new Intl.DateTimeFormat("id-ID", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Jakarta" });
export const formatDate = (iso: string) => DATE.format(new Date(iso));

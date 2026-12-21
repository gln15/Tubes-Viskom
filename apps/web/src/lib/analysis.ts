import type { GroundResult, Location, ScreenResult } from "./api/client";
import { BORDERLINE_MARGIN, CLASS_LABELS, DISCLAIMER_SHORT } from "./constants";

const PCT = new Intl.NumberFormat("id-ID", { style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1 });
/** Indonesian percent with one decimal: 0.734 → "73,4%". */
export const formatPct = (v: number) => PCT.format(v);

/** What the overlay, the findings list and the report need, from either response. */
export type Finding = {
  label: string;
  class_name: string;
  confidence_score: number;
  prob_no_finding: number;
  bbox_normalized: number[];
  location: Location;
  central: boolean; // heart/aorta: no lung side (same as the training phrases)
  attention_map: number[][] | null;
};

/** The API's decision rule; both thresholds come from the response, the first one from the slider. */
export type Rule = { threshold: number; nofind: number };

const CENTRAL_CLASSES = new Set([0, 3]);

const finding = (classId: number, r: Omit<Finding, "label" | "central">): Finding => ({
  label: CLASS_LABELS[classId] ?? r.class_name,
  central: CENTRAL_CLASSES.has(classId),
  class_name: r.class_name,
  confidence_score: r.confidence_score,
  prob_no_finding: r.prob_no_finding,
  bbox_normalized: r.bbox_normalized,
  location: r.location,
  attention_map: r.attention_map,
});

export const fromGround = (r: GroundResult): Finding[] => [finding(r.class_id, r)];

/** Screening rows, most confident first. */
export const fromScreen = (r: ScreenResult): Finding[] =>
  r.findings.map((f) => finding(f.query_class_id, f)).sort((a, b) => b.confidence_score - a.confidence_score);

/** Same rule as the API's finding_detected, so the slider re-evaluates it locally without a new request. */
export function isFindingShown(f: Pick<Finding, "class_name" | "confidence_score" | "prob_no_finding">, rule: Rule): boolean {
  return f.class_name !== "No finding" && f.confidence_score >= rule.threshold && f.prob_no_finding < rule.nofind;
}

const SIDE = { right: "kanan", left: "kiri", central: "sentral" } as const;
const ZONE = { upper: "atas", mid: "tengah", lower: "bawah" } as const;

/** Patient terms (PA/AP: image left = patient right), computed on the server from the box centre. */
export function describeLocation(f: Pick<Finding, "location" | "central">): string {
  if (f.central) return "regio jantung/mediastinum";
  const { side, zone } = f.location;
  return side === "central" ? `regio sentral zona ${ZONE[zone]}` : `lapang paru ${SIDE[side]} zona ${ZONE[zone]}`;
}

type AnalysisInput =
  | { kind: "screen"; findings: Finding[]; rule: Rule }
  | { kind: "ground"; findings: Finding[]; rule: Rule; prompt: string; promptEn: string };

/** Draft narrative for the doctor to edit; wording says "curiga", never "diagnosis" (AGENTS.md rule 17). */
export function buildAnalysis(a: AnalysisInput): string {
  const thr = formatPct(a.rule.threshold);
  const shown = a.findings.filter((f) => isFindingShown(f, a.rule));
  const lines: string[] = [];

  if (a.kind === "ground") {
    const f = a.findings[0];
    lines.push(`Kueri: "${a.prompt}" (EN: ${a.promptEn}) · ambang keyakinan ${thr}`);
    if (shown.length) {
      lines.push(`Hasil: ${f.label} terlokalisasi di ${describeLocation(f)}, keyakinan ${formatPct(f.confidence_score)}.`);
    } else if (f.confidence_score >= a.rule.threshold && f.class_name !== "No finding") {
      lines.push(`Hasil: tidak ditemukan temuan signifikan; model menilai citra tanpa temuan (probabilitas ${formatPct(f.prob_no_finding)}).`);
    } else {
      lines.push(`Hasil: tidak ditemukan temuan signifikan untuk kueri ini (keyakinan ${formatPct(f.confidence_score)} di bawah ambang).`);
    }
  } else {
    lines.push(`Skrining otomatis ${a.findings.length} kelas temuan · ambang keyakinan ${thr}`);
    if (shown.length) {
      lines.push(`Temuan curiga (${shown.length}):`);
      shown.forEach((f, i) =>
        lines.push(`${i + 1}. ${f.label}: ${describeLocation(f)}, keyakinan ${formatPct(f.confidence_score)}.`),
      );
    } else {
      lines.push(`Tidak terdeteksi temuan di atas ambang pada ${a.findings.length} kelas yang diskrining.`);
    }
    const near = a.findings.filter(
      (f) =>
        !isFindingShown(f, a.rule) &&
        f.class_name !== "No finding" &&
        f.prob_no_finding < a.rule.nofind &&
        f.confidence_score >= a.rule.threshold - BORDERLINE_MARGIN,
    );
    if (near.length) {
      lines.push(
        `Mendekati ambang (pertimbangkan evaluasi ulang): ${near.map((f) => `${f.label} (${formatPct(f.confidence_score)})`).join(", ")}.`,
      );
    }
    lines.push(
      shown.length
        ? `Kesan: terdapat ${shown.length} temuan curiga yang perlu dikonfirmasi oleh dokter pemeriksa.`
        : "Kesan: tidak tampak temuan signifikan menurut model; tetap korelasikan dengan klinis.",
    );
  }
  lines.push(`Catatan: ${DISCLAIMER_SHORT}`);
  return lines.join("\n");
}

/** One finding as stored in analysis_records.findings (see the 20261221 migration). */
export type StoredFinding = {
  query_class_id: number | null;
  class_id: number;
  class_name: string;
  confidence_score: number;
  prob_no_finding: number;
  bbox_normalized: number[];
  location: Location;
  finding_detected: boolean;
};

/** History rows back into the workspace's Finding list (screening rows most confident first). */
export const fromRecord = (rows: StoredFinding[]): Finding[] =>
  rows
    .map((r) => finding(r.query_class_id ?? r.class_id, { ...r, attention_map: null }))
    .sort((a, b) => b.confidence_score - a.confidence_score);

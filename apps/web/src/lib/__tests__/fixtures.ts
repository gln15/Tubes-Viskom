import type { GroundResult, ScreenFinding, ScreenResult } from "../api/client";

export const result = (over: Partial<GroundResult> = {}): GroundResult => ({
  status: "success",
  request_id: "r1",
  model_version: "v1",
  prompt_original_id: "Deteksi area efusi pleura",
  prompt_translated_en: "pleural effusion",
  finding_detected: true,
  confidence_score: 0.8,
  threshold_used: 0.5,
  prob_nofind_threshold_used: 0.5,
  class_id: 10,
  class_name: "Pleural effusion",
  prob_no_finding: 0.05,
  bbox_normalized: [0.1, 0.2, 0.5, 0.6],
  bbox_pixels: [100, 100, 500, 300],
  image_size: [1000, 500],
  location: { side: "right", zone: "lower" },
  input_format: "png",
  attention_map: null,
  grounded_image_base64: null,
  warnings: [],
  inference_time_ms: 900,
  retention_policy: "zero_retention_purged",
  ...over,
});

export const pngFile = (name = "cxr.png", type = "image/png", size = 1024) =>
  new File([new Uint8Array(size)], name, { type });

const LABELS = ["Aortic enlargement", "Atelectasis", "Calcification", "Cardiomegaly", "Consolidation", "ILD", "Infiltration", "Lung Opacity", "Nodule/Mass", "Other lesion", "Pleural effusion", "Pleural thickening", "Pneumothorax", "Pulmonary fibrosis"];

/** 14 rows; class k has confidence conf[k] (default 0.1). */
export const screen = (conf: Record<number, number> = {}, over: Partial<ScreenResult> = {}): ScreenResult => ({
  status: "success",
  request_id: "r2",
  model_version: "v1",
  threshold_used: 0.5,
  prob_nofind_threshold_used: 0.5,
  image_size: [1000, 500],
  input_format: "png",
  findings: LABELS.map(
    (name, k): ScreenFinding => ({
      query_class_id: k,
      query_class_name: name,
      prompt_en: name.toLowerCase(),
      finding_detected: (conf[k] ?? 0.1) >= 0.5,
      confidence_score: conf[k] ?? 0.1,
      class_id: k,
      class_name: name,
      prob_no_finding: 0.05,
      bbox_normalized: [0.1, 0.6, 0.4, 0.9],
      location: { side: k === 3 ? "central" : "right", zone: "lower" },
      attention_map: [[0.5]],
    }),
  ),
  inference_time_ms: 1000,
  retention_policy: "zero_retention_purged",
  ...over,
});

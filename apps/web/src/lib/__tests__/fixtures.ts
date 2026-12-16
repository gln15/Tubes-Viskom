import type { GroundResult } from "../api/client";

export const result = (over: Partial<GroundResult> = {}): GroundResult => ({
  status: "success",
  request_id: "r1",
  model_version: "v1",
  prompt_original_id: "Deteksi area efusi pleura",
  prompt_translated_en: "pleural effusion",
  finding_detected: true,
  confidence_score: 0.8,
  threshold_used: 0.5,
  class_id: 10,
  class_name: "Pleural effusion",
  prob_no_finding: 0.05,
  bbox_normalized: [0.1, 0.2, 0.5, 0.6],
  bbox_pixels: [100, 100, 500, 300],
  image_size: [1000, 500],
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

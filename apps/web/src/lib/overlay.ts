import type { GroundResult } from "./api/client";
import { DISCLAIMER_SHORT } from "./constants";

export const BOX_COLOR = "#22D3EE";
const NOT_FOUND_TEXT = "Tidak ditemukan temuan signifikan";

const PCT = new Intl.NumberFormat("id-ID", { style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1 });
/** Indonesian percent with one decimal: 0.734 → "73,4%". */
export const formatPct = (v: number) => PCT.format(v);

export function bboxToCanvas(bbox: readonly number[], w: number, h: number) {
  const [x1, y1, x2, y2] = bbox;
  return { x: x1 * w, y: y1 * h, w: x2 * w - x1 * w, h: y2 * h - y1 * h };
}

export function exportScale(w: number, h: number, maxSide = 4096): number {
  return Math.min(1, maxSide / Math.max(w, h));
}

/** The slider re-evaluates the API's decision locally, without a new request. */
export function isFindingShown(result: GroundResult, threshold: number): boolean {
  return result.class_name !== "No finding" && result.confidence_score >= threshold;
}

const pad = (n: number) => String(n).padStart(2, "0");

export function exportFileName(d: Date): string {
  const date = `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}`;
  const time = `${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`;
  return `thoraxground_result_${date}-${time}.png`;
}

/** Jet colormap, matching the OpenCV COLORMAP_JET used by the ML package. */
export function jet(v: number): [number, number, number] {
  const c = (x: number) => Math.round(255 * Math.min(1, Math.max(0, x)));
  return [c(1.5 - Math.abs(4 * v - 3)), c(1.5 - Math.abs(4 * v - 2)), c(1.5 - Math.abs(4 * v - 1))];
}

function drawAttention(ctx: CanvasRenderingContext2D, map: number[][], w: number, h: number) {
  const rows = map.length;
  const cols = map[0]?.length ?? 0;
  const flat = map.flat();
  const min = Math.min(...flat);
  const range = Math.max(...flat) - min || 1;
  const small = document.createElement("canvas");
  small.width = cols;
  small.height = rows;
  const sctx = small.getContext("2d");
  if (!sctx) return;
  const img = sctx.createImageData(cols, rows);
  flat.forEach((v, i) => {
    const [r, g, b] = jet((v - min) / range);
    img.data.set([r, g, b, 255], i * 4);
  });
  sctx.putImageData(img, 0, 0);
  ctx.save();
  ctx.globalAlpha = 0.4;
  ctx.imageSmoothingEnabled = true; // bilinear upsample of the 16×16 grid
  ctx.drawImage(small, 0, 0, w, h);
  ctx.restore();
}

function drawLabel(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, size: number, bg: string) {
  ctx.font = `600 ${size}px Figtree, system-ui, sans-serif`;
  const padX = size * 0.4;
  const boxW = ctx.measureText(text).width + padX * 2;
  const boxH = size * 1.4;
  const top = Math.max(0, y - boxH);
  ctx.fillStyle = bg;
  ctx.fillRect(x, top, boxW, boxH);
  ctx.fillStyle = "#000000";
  ctx.textBaseline = "middle";
  ctx.fillText(text, x + padX, top + boxH / 2);
}

export type OverlayOptions = { threshold: number; showAttention: boolean };

/** Draw the image, optional attention heatmap and the box (or the not-found note) at w×h. */
export function drawOverlay(
  ctx: CanvasRenderingContext2D,
  img: CanvasImageSource,
  w: number,
  h: number,
  result: GroundResult,
  opts: OverlayOptions,
): void {
  ctx.drawImage(img, 0, 0, w, h);
  if (opts.showAttention && result.attention_map) drawAttention(ctx, result.attention_map, w, h);
  const unit = Math.max(w, h) / 100;
  if (isFindingShown(result, opts.threshold)) {
    const b = bboxToCanvas(result.bbox_normalized, w, h);
    ctx.strokeStyle = BOX_COLOR;
    ctx.lineWidth = Math.max(2, unit * 0.4);
    ctx.strokeRect(b.x, b.y, b.w, b.h);
    drawLabel(ctx, `${result.class_name} ${formatPct(result.confidence_score)}`, b.x, b.y, unit * 2.2, BOX_COLOR);
  } else {
    drawLabel(ctx, NOT_FOUND_TEXT, unit * 2, unit * 5, unit * 2.2, "#E2E8F0");
  }
}

/** Render at most 4096 px on the long side, with the disclaimer band embedded (AGENTS.md rule 17). */
export function renderExport(img: HTMLImageElement, result: GroundResult, opts: OverlayOptions): HTMLCanvasElement {
  const s = exportScale(img.naturalWidth, img.naturalHeight);
  const w = Math.round(img.naturalWidth * s);
  const h = Math.round(img.naturalHeight * s);
  const band = Math.round(Math.max(28, w * 0.035));
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h + band;
  const ctx = canvas.getContext("2d");
  if (!ctx) return canvas;
  drawOverlay(ctx, img, w, h, result, opts);
  ctx.fillStyle = "#000000";
  ctx.fillRect(0, h, w, band);
  ctx.fillStyle = "#FFFFFF";
  ctx.textBaseline = "middle";
  const text = `ThoraxGround · ${DISCLAIMER_SHORT} · ${new Date().toLocaleString("id-ID")}`;
  let size = band * 0.45;
  ctx.font = `500 ${size}px system-ui, sans-serif`;
  const tw = ctx.measureText(text).width;
  if (tw > w * 0.96) size *= (w * 0.96) / tw;
  ctx.font = `500 ${size}px system-ui, sans-serif`;
  ctx.fillText(text, w * 0.02, h + band / 2);
  return canvas;
}

/** Download from the browser only; nothing is uploaded or stored. */
export function downloadResultPng(img: HTMLImageElement, result: GroundResult, opts: OverlayOptions): void {
  renderExport(img, result, opts).toBlob((blob) => {
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = exportFileName(new Date());
    a.click();
    URL.revokeObjectURL(url);
  }, "image/png");
}

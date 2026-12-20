"use client";

import { CircleCheck, CircleSlash, Download, Languages, RotateCcw, TriangleAlert } from "lucide-react";
import type { GroundResult } from "@/lib/api/client";
import { formatPct as pct, isFindingShown } from "@/lib/overlay";

export function ResultDetails({
  result,
  threshold,
  showAttention,
  onThreshold,
  onToggleAttention,
  onDownload,
  onReset,
}: {
  result: GroundResult;
  threshold: number;
  showAttention: boolean;
  onThreshold: (v: number) => void;
  onToggleAttention: () => void;
  onDownload: () => void;
  onReset: () => void;
}) {
  const shown = isFindingShown(result, threshold);
  return (
    <section aria-labelledby="result-title" className="space-y-4">
      <h2 id="result-title" className="text-sm font-semibold text-fg">
        <span className="text-muted tabular-nums">3.</span> Hasil
      </h2>

      <div className={`rounded-xl border p-4 ${shown ? "border-primary/50 bg-primary/5" : "border-border bg-surface-2"}`}>
        <div className="flex items-start gap-3">
          {shown ? (
            <CircleCheck aria-hidden className="mt-0.5 size-5 shrink-0 text-primary" />
          ) : (
            <CircleSlash aria-hidden className="mt-0.5 size-5 shrink-0 text-muted" />
          )}
          <div className="min-w-0">
            <p className="font-heading text-lg font-semibold">
              {shown ? result.class_name : "Tidak ditemukan temuan signifikan"}
            </p>
            <p className="text-sm text-muted">
              Keyakinan <span className="font-semibold text-fg tabular-nums">{pct(result.confidence_score)}</span> ·
              ambang <span className="tabular-nums">{pct(threshold)}</span>
            </p>
          </div>
        </div>
        <p className="mt-3 flex items-start gap-2 text-sm text-muted">
          <Languages aria-hidden className="mt-0.5 size-4 shrink-0" />
          <span>
            Diterjemahkan: <span className="text-fg italic">“{result.prompt_translated_en}”</span>
          </span>
        </p>
      </div>

      {result.warnings.includes("QUERY_OUT_OF_VOCAB") && (
        <p role="status" className="flex gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm text-warning">
          <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
          Kueri tidak memuat temuan yang dikenali model. Coba salah satu pilihan cepat di atas.
        </p>
      )}

      <div>
        <label htmlFor="threshold" className="flex justify-between text-sm font-medium">
          Ambang keyakinan <span className="tabular-nums text-muted">{pct(threshold)}</span>
        </label>
        <input
          id="threshold"
          type="range"
          min={0.05}
          max={0.95}
          step={0.05}
          value={threshold}
          aria-valuetext={pct(threshold)}
          onChange={(e) => onThreshold(Number(e.target.value))}
          className="mt-2 w-full cursor-pointer accent-primary"
        />
        <p className="mt-1 text-xs text-muted">Mengubah tampilan secara lokal, tanpa analisis ulang.</p>
      </div>

      <label className="flex cursor-pointer items-center justify-between gap-3 text-sm font-medium">
        Tampilkan peta atensi
        <input
          type="checkbox"
          role="switch"
          checked={showAttention}
          disabled={!result.attention_map}
          onChange={onToggleAttention}
          className="size-5 cursor-pointer accent-primary disabled:cursor-not-allowed"
        />
      </label>

      <div className="grid grid-cols-2 gap-3">
        <button
          type="button"
          onClick={onDownload}
          className="inline-flex h-11 cursor-pointer items-center justify-center gap-2 rounded-lg border border-border font-medium transition-colors hover:border-primary hover:text-primary"
        >
          <Download aria-hidden className="size-4" /> Unduh PNG
        </button>
        <button
          type="button"
          onClick={onReset}
          className="inline-flex h-11 cursor-pointer items-center justify-center gap-2 rounded-lg border border-border font-medium transition-colors hover:border-primary hover:text-primary"
        >
          <RotateCcw aria-hidden className="size-4" /> Analisis Baru
        </button>
      </div>
      <p className="text-xs text-muted">
        {result.model_version} · {result.inference_time_ms} ms
      </p>
    </section>
  );
}

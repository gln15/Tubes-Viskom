"use client";

import {
  CircleCheck,
  CircleSlash,
  ClipboardCopy,
  Download,
  FileText,
  Languages,
  RefreshCw,
  RotateCcw,
  Save,
  TriangleAlert,
} from "lucide-react";
import { useState } from "react";
import { describeLocation, type Finding, isFindingShown, type Rule } from "@/lib/analysis";
import type { GroundResult } from "@/lib/api/client";
import { formatPct as pct } from "@/lib/overlay";

const BUTTON =
  "inline-flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-lg border border-border px-3 font-medium transition-colors hover:border-primary hover:text-primary";

function GroundSummary({ result, finding, rule }: { result: GroundResult; finding: Finding; rule: Rule }) {
  const shown = isFindingShown(finding, rule);
  return (
    <div className={`rounded-xl border p-4 ${shown ? "border-primary/50 bg-primary/5" : "border-border bg-surface-2"}`}>
      <div className="flex items-start gap-3">
        {shown ? (
          <CircleCheck aria-hidden className="mt-0.5 size-5 shrink-0 text-primary" />
        ) : (
          <CircleSlash aria-hidden className="mt-0.5 size-5 shrink-0 text-muted" />
        )}
        <div className="min-w-0">
          <p className="font-heading text-lg font-semibold">{shown ? finding.label : "Tidak ditemukan temuan signifikan"}</p>
          {shown && <p className="text-sm text-fg">Lokasi: {describeLocation(finding)}</p>}
          <p className="text-sm text-muted">
            Keyakinan <span className="font-semibold text-fg tabular-nums">{pct(finding.confidence_score)}</span> ·
            ambang <span className="tabular-nums">{pct(rule.threshold)}</span>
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
  );
}

function ScreenList({
  findings,
  rule,
  selected,
  onSelect,
}: {
  findings: Finding[];
  rule: Rule;
  selected: number | null;
  onSelect: (i: number) => void;
}) {
  // Box numbers on the image: 1..n over the shown findings, in list order.
  const numbers: (number | null)[] = [];
  let nShown = 0;
  for (const f of findings) numbers.push(isFindingShown(f, rule) ? ++nShown : null);
  return (
    <div className="space-y-2">
      <p className="text-sm">
        <span className="font-semibold">{nShown ? `${nShown} temuan curiga` : "Tidak ada temuan di atas ambang"}</span>
        <span className="text-muted"> dari {findings.length} kelas · klik untuk menyorot</span>
      </p>
      <ul className="max-h-80 divide-y divide-border overflow-y-auto rounded-xl border border-border">
        {findings.map((f, i) => {
          const shown = numbers[i] !== null;
          return (
            <li key={f.label}>
              <button
                type="button"
                aria-pressed={selected === i}
                onClick={() => onSelect(i)}
                className={`flex w-full cursor-pointer items-center gap-3 px-3 py-2 text-left text-sm transition-colors hover:bg-surface-2 aria-pressed:bg-primary/10 ${shown ? "" : "text-muted"}`}
              >
                <span className="w-5 shrink-0 text-center font-semibold tabular-nums">{numbers[i] ?? "–"}</span>
                <span className="min-w-0 flex-1">
                  <span className={shown ? "font-medium text-fg" : ""}>{f.label}</span>
                  {shown && <span className="block text-xs text-muted">{describeLocation(f)}</span>}
                </span>
                <span className={`tabular-nums ${shown ? "font-semibold text-primary" : ""}`}>{pct(f.confidence_score)}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function ResultDetails({
  result,
  findings,
  rule,
  showAttention,
  selected,
  analysisText,
  modelInfo,
  onThreshold,
  onToggleAttention,
  onSelect,
  onAnalysisChange,
  onAnalysisRegenerate,
  onDownload,
  onReport,
  onReset,
  onSaveNotes,
  notesStatus = "idle",
}: {
  result: GroundResult | null; // null in screening mode
  findings: Finding[];
  rule: Rule;
  showAttention: boolean;
  selected: number | null;
  analysisText: string;
  modelInfo: string;
  onThreshold: (v: number) => void;
  onToggleAttention: () => void;
  onSelect: (i: number) => void;
  onAnalysisChange: (text: string) => void;
  onAnalysisRegenerate: () => void;
  onDownload: () => void;
  onReport: () => void;
  onReset: () => void;
  onSaveNotes?: () => void; // only when the result was stored in the history
  notesStatus?: "idle" | "saved" | "error";
}) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await navigator.clipboard?.writeText(analysisText);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <section aria-labelledby="result-title" className="space-y-4">
      <h2 id="result-title" className="text-sm font-semibold text-fg">
        <span className="text-muted tabular-nums">3.</span> Hasil {result ? "" : "skrining"}
      </h2>

      {result ? (
        <GroundSummary result={result} finding={findings[0]} rule={rule} />
      ) : (
        <ScreenList findings={findings} rule={rule} selected={selected} onSelect={onSelect} />
      )}

      {result?.warnings.includes("QUERY_OUT_OF_VOCAB") && (
        <p role="status" className="flex gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm text-warning">
          <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
          Kueri tidak memuat temuan yang dikenali model. Coba salah satu pilihan cepat di atas.
        </p>
      )}

      <div>
        <label htmlFor="threshold" className="flex justify-between text-sm font-medium">
          Ambang keyakinan <span className="tabular-nums text-muted">{pct(rule.threshold)}</span>
        </label>
        <input
          id="threshold"
          type="range"
          min={0.05}
          max={0.95}
          step={0.05}
          value={rule.threshold}
          aria-valuetext={pct(rule.threshold)}
          onChange={(e) => onThreshold(Number(e.target.value))}
          className="mt-2 w-full cursor-pointer accent-primary"
        />
        <p className="mt-1 text-xs text-muted">
          Satu ambang untuk kotak, daftar, analisis, dan ekspor. Diubah secara lokal, tanpa analisis ulang.
        </p>
      </div>

      <label className="flex cursor-pointer items-center justify-between gap-3 text-sm font-medium">
        {result ? "Tampilkan peta atensi" : "Tampilkan peta atensi (temuan disorot)"}
        <input
          type="checkbox"
          role="switch"
          checked={showAttention}
          disabled={!findings.some((f) => f.attention_map)}
          onChange={onToggleAttention}
          className="size-5 cursor-pointer accent-primary disabled:cursor-not-allowed"
        />
      </label>

      <div>
        <div className="flex items-center justify-between">
          <label htmlFor="analysis" className="text-sm font-medium">
            Analisis
          </label>
          <span className="flex gap-1">
            <button type="button" onClick={() => void copy()} className="inline-flex min-h-9 cursor-pointer items-center gap-1 rounded-md px-2 text-xs font-medium text-primary hover:bg-primary/10">
              <ClipboardCopy aria-hidden className="size-3.5" /> {copied ? "Tersalin" : "Salin"}
            </button>
            <button type="button" onClick={onAnalysisRegenerate} className="inline-flex min-h-9 cursor-pointer items-center gap-1 rounded-md px-2 text-xs font-medium text-primary hover:bg-primary/10">
              <RefreshCw aria-hidden className="size-3.5" /> Buat ulang
            </button>
          </span>
        </div>
        <textarea
          id="analysis"
          rows={8}
          value={analysisText}
          onChange={(e) => onAnalysisChange(e.target.value)}
          className="mt-1 block w-full resize-y rounded-lg border border-border-strong bg-bg p-3 text-sm leading-relaxed focus:border-primary"
        />
        <p className="mt-1 text-xs text-muted">Draf otomatis dari hasil model; lengkapi dengan penilaian Anda sebelum diekspor.</p>
        {onSaveNotes && (
          <div className="mt-2 flex items-center gap-3">
            <button type="button" onClick={onSaveNotes} className={`${BUTTON} min-h-9 text-sm`}>
              <Save aria-hidden className="size-4" /> Simpan ke riwayat
            </button>
            <span role="status" className={`text-xs ${notesStatus === "error" ? "text-danger" : "text-success"}`}>
              {notesStatus === "saved" ? "Tersimpan" : notesStatus === "error" ? "Gagal menyimpan. Coba lagi sebentar." : ""}
            </span>
          </div>
        )}
      </div>

      <div className="grid grid-cols-2 gap-3">
        <button type="button" onClick={onDownload} className={BUTTON}>
          <Download aria-hidden className="size-4" /> Unduh PNG
        </button>
        <button type="button" onClick={onReport} className={BUTTON}>
          <FileText aria-hidden className="size-4" /> Laporan PDF
        </button>
        <button type="button" onClick={onReset} className={`${BUTTON} col-span-2`}>
          <RotateCcw aria-hidden className="size-4" /> Analisis Baru
        </button>
      </div>
      <p className="text-xs text-muted">{modelInfo}</p>
    </section>
  );
}

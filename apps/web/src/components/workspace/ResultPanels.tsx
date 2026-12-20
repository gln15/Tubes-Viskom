"use client";

import { Loader2, ScanSearch } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { GroundResult } from "@/lib/api/client";
import { drawOverlay, formatPct, isFindingShown, type OverlayOptions } from "@/lib/overlay";

const DISPLAY_MAX_SIDE = 2048; // enough for a sharp on-screen canvas without huge memory on tablets

function Panel({ title, dark, children }: { title: string; dark: boolean; children: React.ReactNode }) {
  return (
    <figure className={`flex min-h-72 flex-col overflow-hidden rounded-xl border border-border ${dark ? "bg-black" : "bg-surface-2"}`}>
      <figcaption className="border-b border-border bg-surface px-4 py-2 text-sm font-medium text-fg">
        {title}
      </figcaption>
      <div className="relative flex flex-1 items-center justify-center p-2">{children}</div>
    </figure>
  );
}

function Placeholder({ text, busy = false }: { text: string; busy?: boolean }) {
  const Icon = busy ? Loader2 : ScanSearch;
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-16 text-center text-sm text-muted">
      <Icon aria-hidden className={`size-8 ${busy ? "animate-spin text-primary" : ""}`} />
      {text}
    </div>
  );
}

export function ResultPanels({
  hasFile = false,
  previewUrl,
  result,
  submitting,
  overlay,
  onImage,
}: {
  hasFile?: boolean;
  previewUrl: string | null;
  result: GroundResult | null;
  submitting: boolean;
  overlay: OverlayOptions;
  onImage: (img: HTMLImageElement | null) => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  // Keyed by URL so a stale image is never drawn for a new upload.
  const [loaded, setLoaded] = useState<{ url: string; img: HTMLImageElement } | null>(null);
  const img = loaded && loaded.url === previewUrl ? loaded.img : null;

  useEffect(() => {
    if (!previewUrl) return;
    let live = true;
    const el = new Image();
    el.src = previewUrl;
    el.decode()
      .then(() => {
        if (!live) return;
        setLoaded({ url: previewUrl, img: el });
        onImage(el);
      })
      .catch(() => undefined); // the <img> panel shows the browser's own broken-image state
    return () => {
      live = false;
    };
  }, [previewUrl, onImage]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx || !img || !result) return;
    const s = Math.min(1, DISPLAY_MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
    canvas.width = Math.round(img.naturalWidth * s);
    canvas.height = Math.round(img.naturalHeight * s);
    drawOverlay(ctx, img, canvas.width, canvas.height, result, overlay);
  }, [img, result, overlay]);

  const label = result
    ? `Hasil grounding: ${isFindingShown(result, overlay.threshold) ? `${result.class_name}, keyakinan ${formatPct(result.confidence_score)}` : "tidak ditemukan temuan signifikan"}`
    : undefined;

  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Panel title="Citra asli" dark={!!previewUrl}>
        {previewUrl ? (
          // eslint-disable-next-line @next/next/no-img-element -- local object URL or in-memory data URL
          <img src={previewUrl} alt="Rontgen dada yang diunggah" className="h-auto max-h-[70vh] w-auto max-w-full" />
        ) : (
          <Placeholder
            text={
              hasFile
                ? "File DICOM siap dianalisis. Pratinjau citra akan tampil setelah analisis."
                : "Belum ada citra. Unggah CXR di langkah 1."
            }
          />
        )}
      </Panel>
      <Panel title="Hasil lokalisasi" dark={!!result}>
        {result ? (
          <canvas ref={canvasRef} role="img" aria-label={label} className="h-auto max-h-[70vh] w-auto max-w-full" />
        ) : (
          <Placeholder busy={submitting} text={submitting ? "Menganalisis citra…" : "Hasil akan tampil di sini setelah analisis."} />
        )}
        {submitting && result && (
          <div className="absolute inset-0 flex items-center justify-center bg-black/60" aria-hidden>
            <Loader2 className="size-8 animate-spin text-primary" />
          </div>
        )}
      </Panel>
    </div>
  );
}

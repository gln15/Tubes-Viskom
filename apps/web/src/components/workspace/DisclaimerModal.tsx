"use client";

import { ShieldAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { DISCLAIMER_TEXT, RETENTION_DAYS } from "@/lib/constants";

/** Blocking modal shown at the start of every workspace session (FR-WEB-01). Esc does not dismiss it. */
export function DisclaimerModal({ onAccept }: { onAccept: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    const d = ref.current;
    if (!d || d.open) return;
    if (typeof d.showModal === "function") d.showModal();
    else d.setAttribute("open", ""); // jsdom
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby="disclaimer-title"
      onCancel={(e) => e.preventDefault()}
      className="m-auto w-[min(36rem,calc(100%-2rem))] max-h-[90dvh] overflow-y-auto overscroll-contain rounded-xl border border-border bg-surface p-0 text-fg shadow-xl backdrop:bg-gray-900/40"
    >
      <div className="p-6 sm:p-8">
        <div className="flex items-center gap-3">
          <ShieldAlert aria-hidden className="size-6 shrink-0 text-warning" />
          <h2 id="disclaimer-title" className="text-xl font-semibold">
            Sebelum memulai
          </h2>
        </div>
        <p className="mt-4 text-sm leading-relaxed text-fg">{DISCLAIMER_TEXT}</p>
        <p className="mt-3 text-sm text-muted">
          Citra (sebagai PNG, tanpa metadata pasien DICOM) dan hasil analisis disimpan di riwayat akun Anda selama {RETENTION_DAYS} hari, lalu dihapus otomatis. Hanya Anda dan superadmin yang dapat melihatnya.
        </p>
        <label className="mt-6 flex cursor-pointer items-start gap-3 rounded-lg border border-border p-3">
          <input
            type="checkbox"
            checked={checked}
            onChange={(e) => setChecked(e.target.checked)}
            className="mt-0.5 size-5 shrink-0 accent-primary"
          />
          <span className="text-sm font-medium">Saya memahami dan menyetujui</span>
        </label>
        <button
          type="button"
          disabled={!checked}
          onClick={() => {
            ref.current?.close?.(); // optional: jsdom has no dialog.close
            onAccept();
          }}
          className="mt-4 h-11 w-full cursor-pointer rounded-lg bg-primary font-semibold text-on-primary transition-colors hover:bg-primary-strong disabled:cursor-not-allowed disabled:opacity-50"
        >
          Lanjutkan ke workspace
        </button>
      </div>
    </dialog>
  );
}

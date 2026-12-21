import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { AppHeader } from "@/components/AppHeader";
import { describeLocation, formatPct, fromRecord, isFindingShown } from "@/lib/analysis";
import { DISCLAIMER_TEXT } from "@/lib/constants";
import { formatDate, HISTORY_BUCKET, type HistoryRecord, SIGNED_URL_TTL_S } from "@/lib/history";
import { requireProfile } from "@/lib/supabase/profile";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default async function HistoryDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { supabase, user, profile, verified, superadmin } = await requireProfile("/riwayat");
  if (!UUID.test(id)) notFound();
  const { data } = await supabase
    .from("analysis_records")
    .select("*, doctor_profiles(full_name)")
    .eq("record_id", id)
    .maybeSingle();
  const r = data as HistoryRecord | null;
  if (!r) notFound(); // also when RLS hides another doctor's record
  const { data: signed } = await supabase.storage.from(HISTORY_BUCKET).createSignedUrl(r.image_path, SIGNED_URL_TTL_S);
  const rule = { threshold: r.threshold_used, nofind: r.prob_nofind_threshold_used };
  const findings = fromRecord(r.findings);
  let n = 0;
  const rows = findings.map((f) => ({ f, no: isFindingShown(f, rule) ? ++n : null }));
  const shownCount = n;

  return (
    <>
      <AppHeader current="/riwayat" email={user.email} profile={profile} verified={verified} superadmin={superadmin} />
      <main className="flex-1 space-y-4 p-4 sm:p-6">
        <Link href="/riwayat" className="inline-flex min-h-10 items-center gap-1 text-sm font-medium text-primary">
          <ArrowLeft aria-hidden className="size-4" /> Kembali ke riwayat
        </Link>
        <div>
          <h1 className="font-heading text-xl font-semibold">
            {r.kind === "screen" ? "Skrining 14 temuan" : `Kueri: ${r.prompt}`}
          </h1>
          <p className="text-sm text-muted">
            {formatDate(r.created_at)} · {r.doctor_profiles?.full_name} · ambang {formatPct(r.threshold_used)} ·{" "}
            {r.input_format.toUpperCase()} {r.image_width}×{r.image_height} · {r.model_version}
          </p>
        </div>

        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_26rem]">
          <figure className="flex items-center justify-center rounded-xl border border-border bg-black p-2">
            {signed?.signedUrl ? (
              <div className="relative">
                {/* eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL of a private object */}
                <img src={signed.signedUrl} alt="Rontgen dada tersimpan" className="h-auto max-h-[75vh] w-auto max-w-full" />
                {rows
                  .filter(({ no }) => no !== null)
                  .map(({ f, no }, k, shown) => {
                    const [x1, y1, x2, y2] = f.bbox_normalized;
                    // Badges of boxes sharing a top-left corner sit side by side instead of on top of each other.
                    const slot = shown
                      .slice(0, k)
                      .filter(({ f: g }) => Math.abs(g.bbox_normalized[0] - x1) < 0.04 && Math.abs(g.bbox_normalized[1] - y1) < 0.04).length;
                    return (
                      <div
                        key={f.label}
                        aria-hidden
                        className="absolute border-2 border-[#22D3EE]"
                        style={{ left: `${x1 * 100}%`, top: `${y1 * 100}%`, width: `${(x2 - x1) * 100}%`, height: `${(y2 - y1) * 100}%` }}
                      >
                        <span
                          className="absolute -top-5 bg-[#22D3EE] px-1 text-xs font-semibold text-black"
                          style={{ left: `${slot * 1.5}rem` }}
                        >
                          {shownCount > 1 ? no : f.label}
                        </span>
                      </div>
                    );
                  })}
              </div>
            ) : (
              <p className="p-8 text-sm text-muted">Citra tidak tersedia (mungkin sudah melewati masa simpan).</p>
            )}
          </figure>

          <section className="space-y-4">
            <table className="w-full text-sm">
              <caption className="sr-only">Hasil per temuan</caption>
              <thead>
                <tr className="border-b border-border text-left text-muted">
                  <th className="py-1 font-medium">No.</th>
                  <th className="font-medium">Temuan</th>
                  <th className="font-medium">Lokasi</th>
                  <th className="text-right font-medium">Keyakinan</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(({ f, no }) => (
                  <tr key={f.label} className={`border-b border-border ${no ? "" : "text-muted"}`}>
                    <td className="py-1.5 tabular-nums">{no ?? "–"}</td>
                    <td className={no ? "font-medium" : ""}>{f.label}</td>
                    <td>{no ? describeLocation(f) : "–"}</td>
                    <td className="text-right tabular-nums">{formatPct(f.confidence_score)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div>
              <h2 className="text-sm font-semibold">Analisis dokter</h2>
              <p className="mt-1 rounded-lg border border-border bg-surface-2 p-3 text-sm whitespace-pre-wrap">
                {r.notes ?? "Belum ada analisis tersimpan untuk pemeriksaan ini."}
              </p>
            </div>
            <p className="text-xs text-muted">{DISCLAIMER_TEXT}</p>
          </section>
        </div>
      </main>
    </>
  );
}

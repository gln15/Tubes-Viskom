import Link from "next/link";
import { AppHeader } from "@/components/AppHeader";
import { formatPct, fromRecord, isFindingShown } from "@/lib/analysis";
import { formatDate, HISTORY_BUCKET, type HistoryRecord, SIGNED_URL_TTL_S } from "@/lib/history";
import { requireProfile } from "@/lib/supabase/profile";

export default async function HistoryPage() {
  const { supabase, user, profile, verified, superadmin } = await requireProfile("/riwayat");
  // RLS: a doctor gets their own records, a superadmin everyone's.
  const { data, error } = await supabase
    .from("analysis_records")
    .select("*, doctor_profiles(full_name)")
    .order("created_at", { ascending: false })
    .limit(50);
  const records = (data ?? []) as HistoryRecord[];
  const { data: signed } = records.length
    ? await supabase.storage.from(HISTORY_BUCKET).createSignedUrls(records.map((r) => r.image_path), SIGNED_URL_TTL_S)
    : { data: [] };
  const thumb = new Map((signed ?? []).map((s) => [s.path, s.signedUrl]));

  return (
    <>
      <AppHeader current="/riwayat" email={user.email} profile={profile} verified={verified} superadmin={superadmin} />
      <main className="flex-1 space-y-4 p-4 sm:p-6">
        <div>
          <h1 className="font-heading text-xl font-semibold">Riwayat analisis</h1>
          <p className="text-sm text-muted">
            {superadmin ? "Semua dokter" : "Analisis Anda"} · 50 terbaru · citra dan hasil dihapus otomatis setelah masa simpan berakhir.
          </p>
        </div>
        {error && (
          <p role="alert" className="rounded-lg border border-danger/40 bg-danger/10 p-3 text-sm text-danger">
            Riwayat tidak dapat dimuat. Coba muat ulang halaman.
          </p>
        )}
        {!error && records.length === 0 && <p className="text-sm text-muted">Belum ada analisis tersimpan.</p>}
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {records.map((r) => {
            const rule = { threshold: r.threshold_used, nofind: r.prob_nofind_threshold_used };
            const shown = fromRecord(r.findings).filter((f) => isFindingShown(f, rule));
            const url = thumb.get(r.image_path);
            return (
              <li key={r.record_id}>
                <Link
                  href={`/riwayat/${r.record_id}`}
                  className="flex gap-3 rounded-xl border border-border p-3 transition-colors hover:border-primary"
                >
                  <div className="size-24 shrink-0 overflow-hidden rounded-lg bg-black">
                    {/* eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL of a private object */}
                    {url && <img src={url} alt="" className="size-full object-contain" />}
                  </div>
                  <div className="min-w-0 text-sm">
                    <p className="font-medium">{r.kind === "screen" ? "Skrining 14 temuan" : `Kueri: ${r.prompt}`}</p>
                    <p className="text-xs text-muted">
                      {formatDate(r.created_at)}
                      {superadmin && r.doctor_profiles ? ` · ${r.doctor_profiles.full_name}` : ""}
                    </p>
                    <p className={`mt-1 ${shown.length ? "text-primary" : "text-muted"}`}>
                      {shown.length
                        ? shown.map((f) => `${f.label} ${formatPct(f.confidence_score)}`).join(", ")
                        : "Tidak ditemukan temuan signifikan"}
                    </p>
                  </div>
                </Link>
              </li>
            );
          })}
        </ul>
      </main>
    </>
  );
}

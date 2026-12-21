import Link from "next/link";
import { redirect } from "next/navigation";
import { AppHeader } from "@/components/AppHeader";
import { formatDate } from "@/lib/history";
import { requireProfile } from "@/lib/supabase/profile";
import { setDoctor } from "./actions";

type Doctor = {
  user_id: string;
  full_name: string;
  str_number: string;
  sip_number: string;
  hospital_clinic: string;
  verification_status: "verified" | "rejected" | "pending";
  role: "doctor" | "superadmin";
  created_at: string;
};
type Activity = {
  log_id: number;
  event: "login" | "logout" | "analysis" | "admin_update";
  created_at: string;
  detail: { kind?: string; finding_detected?: boolean; record_id?: string; status?: string; role?: string };
  doctor_profiles: { full_name: string } | null;
};

const EVENTS = { login: "Masuk", logout: "Keluar", analysis: "Analisis", admin_update: "Ubah akun" } as const;
const STATUS = { verified: "Aktif", rejected: "Nonaktif", pending: "Menunggu" } as const;
const ROLE = { doctor: "dokter", superadmin: "superadmin" } as const;
const SELECT = "min-h-9 rounded-md border border-border-strong bg-bg px-2 text-sm";

function describe(a: Activity) {
  if (a.event === "analysis") {
    const what = a.detail.kind === "screen" ? "skrining" : "kueri";
    return `${what} · ${a.detail.finding_detected ? "ada temuan curiga" : "tanpa temuan"}`;
  }
  if (a.event === "admin_update") {
    const status = STATUS[a.detail.status as keyof typeof STATUS] ?? a.detail.status;
    const role = ROLE[a.detail.role as keyof typeof ROLE] ?? a.detail.role;
    return `status ${status}, role ${role}`;
  }
  return "";
}

export default async function AdminPage({ searchParams }: { searchParams: Promise<{ event?: string; pesan?: string }> }) {
  const { event, pesan } = await searchParams;
  const { supabase, user, profile, verified, superadmin } = await requireProfile("/admin");
  if (!superadmin) redirect("/workspace");

  const [{ data: doctors }, logs] = await Promise.all([
    supabase.from("doctor_profiles").select("*").order("created_at", { ascending: false }),
    (() => {
      let q = supabase
        .from("activity_logs")
        .select("log_id, event, created_at, detail, doctor_profiles(full_name)")
        .order("created_at", { ascending: false })
        .limit(200);
      if (event && event in EVENTS) q = q.eq("event", event);
      return q;
    })(),
  ]);
  // Without generated DB types supabase-js types the many-to-one embed as an array; PostgREST returns an object.
  const activity = (logs.data ?? []) as unknown as Activity[];

  return (
    <>
      <AppHeader current="/admin" email={user.email} profile={profile} verified={verified} superadmin={superadmin} />
      <main className="flex-1 space-y-8 p-4 sm:p-6">
        <h1 className="font-heading text-xl font-semibold">Admin</h1>
        {pesan && (
          <p role="status" className={`rounded-lg border p-3 text-sm ${pesan === "tersimpan" ? "border-success/40 bg-success/10 text-success" : "border-danger/40 bg-danger/10 text-danger"}`}>
            {pesan === "tersimpan" ? "Perubahan akun tersimpan." : "Perubahan akun gagal disimpan."}
          </p>
        )}

        <section aria-labelledby="akun" className="space-y-3">
          <h2 id="akun" className="font-semibold">Akun dokter</h2>
          <div className="overflow-x-auto rounded-xl border border-border">
            <table className="w-full text-sm">
              <thead className="bg-surface-2 text-left text-muted">
                <tr>
                  <th className="px-3 py-2 font-medium">Nama</th>
                  <th className="px-3 py-2 font-medium">STR / SIP</th>
                  <th className="px-3 py-2 font-medium">RS/klinik</th>
                  <th className="px-3 py-2 font-medium">Terdaftar</th>
                  <th className="px-3 py-2 font-medium">Status &amp; role</th>
                </tr>
              </thead>
              <tbody>
                {((doctors ?? []) as Doctor[]).map((d) => (
                  <tr key={d.user_id} className="border-t border-border">
                    <td className="px-3 py-2 font-medium">{d.full_name}</td>
                    <td className="px-3 py-2 tabular-nums">
                      {d.str_number}
                      <span className="block text-xs text-muted">{d.sip_number}</span>
                    </td>
                    <td className="px-3 py-2">{d.hospital_clinic}</td>
                    <td className="px-3 py-2 text-muted">{formatDate(d.created_at)}</td>
                    <td className="px-3 py-2">
                      {d.user_id === user.id ? (
                        <span className="text-muted">
                          {STATUS[d.verification_status]} · {d.role} (akun Anda)
                        </span>
                      ) : (
                        <form action={setDoctor} className="flex flex-wrap items-center gap-2">
                          <input type="hidden" name="user_id" value={d.user_id} />
                          <select name="status" defaultValue={d.verification_status} aria-label={`Status ${d.full_name}`} className={SELECT}>
                            {Object.entries(STATUS).map(([v, l]) => (
                              <option key={v} value={v}>
                                {l}
                              </option>
                            ))}
                          </select>
                          <select name="role" defaultValue={d.role} aria-label={`Role ${d.full_name}`} className={SELECT}>
                            <option value="doctor">Dokter</option>
                            <option value="superadmin">Superadmin</option>
                          </select>
                          <button type="submit" className="min-h-9 cursor-pointer rounded-md bg-primary px-3 text-sm font-medium text-on-primary hover:bg-primary-strong">
                            Simpan
                          </button>
                        </form>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section aria-labelledby="log" className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="log" className="font-semibold">Log aktivitas</h2>
            <nav aria-label="Filter log" className="flex flex-wrap gap-1 text-sm">
              {[["", "Semua"], ...Object.entries(EVENTS)].map(([v, l]) => (
                <Link
                  key={v}
                  href={v ? `/admin?event=${v}` : "/admin"}
                  aria-current={(event ?? "") === v ? "page" : undefined}
                  className="inline-flex min-h-9 items-center rounded-full border border-border px-3 hover:border-primary aria-[current=page]:border-primary aria-[current=page]:bg-primary/10 aria-[current=page]:text-primary"
                >
                  {l}
                </Link>
              ))}
            </nav>
          </div>
          <div className="overflow-x-auto rounded-xl border border-border">
            <table className="w-full text-sm">
              <thead className="bg-surface-2 text-left text-muted">
                <tr>
                  <th className="px-3 py-2 font-medium">Waktu</th>
                  <th className="px-3 py-2 font-medium">Pengguna</th>
                  <th className="px-3 py-2 font-medium">Aktivitas</th>
                  <th className="px-3 py-2 font-medium">Keterangan</th>
                </tr>
              </thead>
              <tbody>
                {activity.map((a) => (
                  <tr key={a.log_id} className="border-t border-border">
                    <td className="px-3 py-2 whitespace-nowrap text-muted">{formatDate(a.created_at)}</td>
                    <td className="px-3 py-2">{a.doctor_profiles?.full_name}</td>
                    <td className="px-3 py-2">{EVENTS[a.event]}</td>
                    <td className="px-3 py-2">
                      {a.event === "analysis" && a.detail.record_id ? (
                        <Link href={`/riwayat/${a.detail.record_id}`} className="text-primary hover:underline">
                          {describe(a)}
                        </Link>
                      ) : (
                        describe(a)
                      )}
                    </td>
                  </tr>
                ))}
                {!activity.length && (
                  <tr>
                    <td colSpan={4} className="px-3 py-4 text-center text-muted">
                      Belum ada aktivitas.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </main>
    </>
  );
}

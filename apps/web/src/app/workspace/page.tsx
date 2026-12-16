import { BadgeCheck, LogOut, ScanLine } from "lucide-react";
import { redirect } from "next/navigation";
import { ServerStatus } from "@/components/workspace/ServerStatus";
import { Workspace } from "@/components/workspace/Workspace";
import { DISCLAIMER_TEXT } from "@/lib/constants";
import { createServerSupabase } from "@/lib/supabase/server";

export default async function WorkspacePage() {
  const supabase = await createServerSupabase();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) redirect("/login?next=/workspace");
  const { data: profile } = await supabase
    .from("doctor_profiles")
    .select("full_name, hospital_clinic, verification_status")
    .eq("user_id", user.id)
    .maybeSingle();
  const verified = profile?.verification_status === "verified";

  return (
    <>
      <header className="sticky top-0 z-10 border-b border-border bg-bg/90 backdrop-blur">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-4">
            <span className="flex items-center gap-2 text-primary">
              <ScanLine aria-hidden className="size-6" />
              <span className="font-heading text-lg font-semibold text-fg">ThoraxGround</span>
            </span>
            <ServerStatus />
          </div>
          <div className="flex items-center gap-4">
            <div className="text-right text-sm leading-tight">
              <p className="font-medium">{profile?.full_name ?? user.email}</p>
              <p className="text-xs text-muted">{profile?.hospital_clinic}</p>
            </div>
            {verified && (
              <span className="hidden items-center gap-1 rounded-full border border-success/40 bg-success/10 px-2.5 py-1 text-xs font-medium text-success sm:inline-flex">
                <BadgeCheck aria-hidden className="size-4" /> STR Terverifikasi
              </span>
            )}
            <form action="/auth/logout" method="post">
              <button
                type="submit"
                className="inline-flex min-h-10 cursor-pointer items-center gap-1.5 rounded-lg border border-border px-3 text-sm font-medium transition-colors hover:border-primary hover:text-primary"
              >
                <LogOut aria-hidden className="size-4" /> Keluar
              </button>
            </form>
          </div>
        </div>
      </header>

      <main className="flex flex-1 flex-col">
        {verified ? (
          <Workspace />
        ) : (
          <p role="alert" className="m-6 rounded-lg border border-warning/40 bg-warning/10 p-4 text-warning">
            Akun Anda belum terverifikasi STR, sehingga analisis belum dapat digunakan.
          </p>
        )}
      </main>

      <footer className="border-t border-border bg-surface px-4 py-3 text-xs leading-relaxed text-muted sm:px-6">
        {DISCLAIMER_TEXT}
      </footer>
    </>
  );
}

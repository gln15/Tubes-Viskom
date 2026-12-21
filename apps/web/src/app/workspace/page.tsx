import { AppHeader } from "@/components/AppHeader";
import { Workspace } from "@/components/workspace/Workspace";
import { DISCLAIMER_TEXT } from "@/lib/constants";
import { requireProfile } from "@/lib/supabase/profile";

export default async function WorkspacePage() {
  const { user, profile, verified, superadmin } = await requireProfile("/workspace");

  return (
    <>
      <AppHeader current="/workspace" email={user.email} profile={profile} verified={verified} superadmin={superadmin} />

      <main className="flex flex-1 flex-col">
        {verified ? (
          <Workspace />
        ) : (
          <p role="alert" className="m-6 rounded-lg border border-warning/40 bg-warning/10 p-4 text-warning">
            Akun Anda belum terverifikasi STR atau sedang dinonaktifkan, sehingga analisis belum dapat digunakan.
          </p>
        )}
      </main>

      <footer className="border-t border-border bg-surface px-4 py-3 text-xs leading-relaxed text-muted sm:px-6 print:hidden">
        {DISCLAIMER_TEXT}
      </footer>
    </>
  );
}

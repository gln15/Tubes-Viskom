import { BadgeCheck, LogOut, ScanLine, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { ServerStatus } from "@/components/workspace/ServerStatus";
import type { Profile } from "@/lib/supabase/profile";

const NAV = [
  { href: "/workspace", label: "Workspace" },
  { href: "/riwayat", label: "Riwayat" },
] as const;

export function AppHeader({
  current,
  email,
  profile,
  verified,
  superadmin,
}: {
  current: string;
  email: string | undefined;
  profile: Profile | null;
  verified: boolean;
  superadmin: boolean;
}) {
  const links = superadmin ? [...NAV, { href: "/admin", label: "Admin" }] : NAV;
  return (
    <header className="sticky top-0 z-10 border-b border-border bg-surface print:hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <div className="flex flex-wrap items-center gap-4">
          <span className="flex items-center gap-2 text-primary">
            <ScanLine aria-hidden className="size-6" />
            <span className="font-heading text-lg font-semibold text-fg">ThoraxGround</span>
          </span>
          <nav aria-label="Navigasi utama" className="flex gap-1">
            {links.map((l) => (
              <Link
                key={l.href}
                href={l.href}
                aria-current={current === l.href ? "page" : undefined}
                className="inline-flex min-h-10 items-center rounded-lg px-3 text-sm font-medium text-muted transition-colors hover:text-primary aria-[current=page]:bg-primary/10 aria-[current=page]:text-primary"
              >
                {l.label}
              </Link>
            ))}
          </nav>
          {current === "/workspace" && <ServerStatus />}
        </div>
        <div className="flex items-center gap-4">
          <div className="text-right text-sm leading-tight">
            <p className="font-medium">{profile?.full_name ?? email}</p>
            <p className="text-xs text-muted">{profile?.hospital_clinic}</p>
          </div>
          {superadmin ? (
            <span className="hidden items-center gap-1 rounded-full border border-primary/40 bg-primary/10 px-2.5 py-1 text-xs font-medium text-primary sm:inline-flex">
              <ShieldCheck aria-hidden className="size-4" /> Superadmin
            </span>
          ) : (
            verified && (
              <span className="hidden items-center gap-1 rounded-full border border-success/40 bg-success/10 px-2.5 py-1 text-xs font-medium text-success sm:inline-flex">
                <BadgeCheck aria-hidden className="size-4" /> STR Terverifikasi
              </span>
            )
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
  );
}

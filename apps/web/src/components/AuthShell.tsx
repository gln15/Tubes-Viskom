import { ScanLine } from "lucide-react";
import type { ReactNode } from "react";
import { DISCLAIMER_SHORT } from "@/lib/constants";

export function AuthShell({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <main className="flex flex-1 items-center justify-center px-4 py-10">
      <div className="w-full max-w-md">
        <div className="mb-6 flex items-center gap-2 text-primary">
          <ScanLine aria-hidden className="size-7" />
          <span className="font-heading text-xl font-semibold tracking-tight text-fg">ThoraxGround</span>
        </div>
        <section className="rounded-2xl border border-border bg-surface p-6 shadow-lg sm:p-8">
          <h1 className="text-2xl font-semibold">{title}</h1>
          <p className="mt-1 text-sm text-muted">{subtitle}</p>
          <div className="mt-6">{children}</div>
        </section>
        <p className="mt-6 text-center text-xs text-muted">{DISCLAIMER_SHORT} Prototipe akademik.</p>
      </div>
    </main>
  );
}

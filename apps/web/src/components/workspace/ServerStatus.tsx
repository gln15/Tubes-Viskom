"use client";

import { useEffect, useState } from "react";
import { checkHealth } from "@/lib/api/client";

type Status = "checking" | "warming" | "ready" | "offline";

const LABEL: Record<Status, string> = {
  checking: "Menghubungkan ke server…",
  warming: "Server sedang dipanaskan…",
  ready: "Server siap",
  offline: "Server tidak terjangkau",
};
const DOT: Record<Status, string> = {
  checking: "bg-muted",
  warming: "bg-warning animate-pulse",
  ready: "bg-success",
  offline: "bg-danger",
};

/** Polls /health until the model is warm; a Cloud Run cold start holds the first request open. */
export function ServerStatus() {
  const [status, setStatus] = useState<Status>("checking");

  useEffect(() => {
    const ctrl = new AbortController();
    let attempt = 0;
    const slow = setTimeout(() => setStatus((s) => (s === "checking" ? "warming" : s)), 3000);
    const poll = async () => {
      while (!ctrl.signal.aborted) {
        const health = await checkHealth(ctrl.signal);
        if (ctrl.signal.aborted) return;
        if (health?.warm) return setStatus("ready");
        attempt += 1;
        setStatus(health ? "warming" : attempt >= 6 ? "offline" : "warming");
        await new Promise((r) => setTimeout(r, 5000));
      }
    };
    void poll();
    return () => {
      ctrl.abort();
      clearTimeout(slow);
    };
  }, []);

  return (
    <p role="status" className="flex items-center gap-2 text-xs text-muted">
      <span aria-hidden className={`size-2 rounded-full ${DOT[status]}`} />
      {LABEL[status]}
    </p>
  );
}

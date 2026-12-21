"use server";

import { redirect } from "next/navigation";
import { createServerSupabase } from "@/lib/supabase/server";

export type LoginState = { message?: string; email?: string };

const safeNext = (v: FormDataEntryValue | null) => {
  const s = typeof v === "string" ? v : "";
  return s.startsWith("/") && !s.startsWith("//") ? s : "/workspace"; // no open redirect
};

export async function login(_prev: LoginState, formData: FormData): Promise<LoginState> {
  const email = String(formData.get("email") ?? "").trim();
  const password = String(formData.get("password") ?? "");
  if (!email || !password) return { message: "Email dan password wajib diisi.", email };
  const supabase = await createServerSupabase();
  const { data, error } = await supabase.auth.signInWithPassword({ email, password });
  if (error) {
    const unconfirmed = error.code === "email_not_confirmed";
    return { message: unconfirmed ? "Email belum dikonfirmasi. Cek kotak masuk Anda." : "Email atau password salah.", email };
  }
  // Activity log (RLS: only the user's own login); a failed insert never blocks the login.
  await supabase.from("activity_logs").insert({ user_id: data.user.id, event: "login" });
  redirect(safeNext(formData.get("next")));
}

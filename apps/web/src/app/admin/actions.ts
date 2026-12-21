"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { createServerSupabase } from "@/lib/supabase/server";

const STATUSES = new Set(["verified", "rejected", "pending"]);
const ROLES = new Set(["doctor", "superadmin"]);

/** The database decides who may do this (admin_set_doctor checks the superadmin role). */
export async function setDoctor(formData: FormData) {
  const userId = String(formData.get("user_id") ?? "");
  const status = String(formData.get("status") ?? "");
  const role = String(formData.get("role") ?? "");
  if (!STATUSES.has(status) || !ROLES.has(role)) redirect("/admin?pesan=gagal");
  const supabase = await createServerSupabase();
  const { error } = await supabase.rpc("admin_set_doctor", { p_user_id: userId, p_status: status, p_role: role });
  revalidatePath("/admin");
  redirect(`/admin?pesan=${error ? "gagal" : "tersimpan"}`);
}

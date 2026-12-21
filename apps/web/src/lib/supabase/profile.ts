import { redirect } from "next/navigation";
import { createServerSupabase } from "./server";

export type Profile = {
  user_id: string;
  full_name: string;
  hospital_clinic: string;
  verification_status: string;
  role: "doctor" | "superadmin";
};

/** The signed-in user and their profile; redirects to /login without a session. */
export async function requireProfile(next: string) {
  const supabase = await createServerSupabase();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) redirect(`/login?next=${next}`);
  const { data } = await supabase
    .from("doctor_profiles")
    .select("user_id, full_name, hospital_clinic, verification_status, role")
    .eq("user_id", user.id)
    .maybeSingle();
  const profile = data as Profile | null;
  return {
    supabase,
    user,
    profile,
    verified: profile?.verification_status === "verified",
    superadmin: profile?.role === "superadmin" && profile.verification_status === "verified",
  };
}

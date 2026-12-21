import { NextResponse } from "next/server";
import { createServerSupabase } from "@/lib/supabase/server";

export async function POST(request: Request) {
  const supabase = await createServerSupabase();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  // Logged while the session is still valid; a failed insert never blocks the logout.
  if (user) await supabase.from("activity_logs").insert({ user_id: user.id, event: "logout" });
  await supabase.auth.signOut();
  return NextResponse.redirect(new URL("/login", request.url), 303);
}

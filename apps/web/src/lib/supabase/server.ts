import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";
import { SUPABASE_ANON_KEY, SUPABASE_COOKIE, supabaseServerUrl } from "./config";

export async function createServerSupabase() {
  const cookieStore = await cookies();
  return createServerClient(supabaseServerUrl(), SUPABASE_ANON_KEY, {
    cookieOptions: SUPABASE_COOKIE,
    cookies: {
      getAll: () => cookieStore.getAll(),
      setAll: (list) => {
        try {
          list.forEach(({ name, value, options }) => cookieStore.set(name, value, options));
        } catch {
          // Called from a Server Component, where cookies are read-only; proxy.ts refreshes the session.
        }
      },
    },
  });
}

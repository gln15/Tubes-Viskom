import { createBrowserClient } from "@supabase/ssr";
import { SUPABASE_ANON_KEY, SUPABASE_COOKIE, SUPABASE_PUBLIC_URL } from "./config";

export function createBrowserSupabase() {
  return createBrowserClient(SUPABASE_PUBLIC_URL, SUPABASE_ANON_KEY, { cookieOptions: SUPABASE_COOKIE });
}

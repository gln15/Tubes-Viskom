// Server code may reach Supabase on a different host than the browser (e.g. host.docker.internal in
// docker compose), so the auth cookie name is fixed instead of derived from the URL.
export const SUPABASE_COOKIE = { name: "sb-thoraxground-auth-token" };
export const SUPABASE_ANON_KEY = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!;
export const SUPABASE_PUBLIC_URL = process.env.NEXT_PUBLIC_SUPABASE_URL!;
export const supabaseServerUrl = () => process.env.SUPABASE_INTERNAL_URL || SUPABASE_PUBLIC_URL;

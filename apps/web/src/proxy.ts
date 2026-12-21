import { createServerClient } from "@supabase/ssr";
import { type NextRequest, NextResponse } from "next/server";
import { SUPABASE_ANON_KEY, SUPABASE_COOKIE, supabaseServerUrl } from "@/lib/supabase/config";

// Adapted from: https://supabase.com/docs/guides/auth/server-side/nextjs (Apache-2.0, supabase/supabase repo) — cookie refresh pattern;
// changed: Next 16 proxy, fixed cookie name, internal URL, /workspace guard and /login redirect.
/** Refreshes the Supabase session cookie and keeps /workspace behind login (FR-AUTH-04). */
export async function proxy(request: NextRequest) {
  let response = NextResponse.next({ request });
  const supabase = createServerClient(
    supabaseServerUrl(),
    SUPABASE_ANON_KEY,
    {
      cookieOptions: SUPABASE_COOKIE,
      cookies: {
        getAll: () => request.cookies.getAll(),
        setAll: (list) => {
          list.forEach(({ name, value }) => request.cookies.set(name, value));
          response = NextResponse.next({ request });
          list.forEach(({ name, value, options }) => response.cookies.set(name, value, options));
        },
      },
    },
  );
  const {
    data: { user },
  } = await supabase.auth.getUser();
  const path = request.nextUrl.pathname;

  const guarded = ["/workspace", "/riwayat", "/admin"].find((p) => path.startsWith(p));
  if (!user && guarded) {
    return NextResponse.redirect(new URL(`/login?next=${guarded}`, request.url));
  }
  if (user && (path === "/login" || path === "/register")) {
    return NextResponse.redirect(new URL("/workspace", request.url));
  }
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|ico)$).*)"],
};

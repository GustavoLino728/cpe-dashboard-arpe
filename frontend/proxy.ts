import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

const PUBLIC_PATHS = ["/login"];
const DISABLED_PATHS = ["/contratos"];

const IGNORED_PREFIXES = ["/_next", "/api", "/favicon.ico", "/logo-"];

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;

  if (IGNORED_PREFIXES.some((prefix) => pathname.startsWith(prefix))) {
    return NextResponse.next();
  }

  const token = request.cookies.get("arpe-access-token")?.value;
  const isPublicPath = PUBLIC_PATHS.some((path) => pathname.startsWith(path));

  if (!token && !isPublicPath) {
    const loginUrl = new URL("/login", request.url);
    return NextResponse.redirect(loginUrl);
  }

  if (
    DISABLED_PATHS.some(
      (disabled) => pathname === disabled || pathname.startsWith(`${disabled}/`)
    )
  ) {
    return NextResponse.redirect(new URL("/atividades", request.url));
  }

  if (token && isPublicPath) {
    const dashboardUrl = new URL("/", request.url);
    return NextResponse.redirect(dashboardUrl);
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|logo-).*)"],
};

import { NextResponse, type NextRequest } from "next/server";
import { getApiConfig } from "./lib/api";
import { accessStatus, authFailure, isOperatorPath, isPublicPath, webAuthStatus } from "./lib/web-auth";

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (getApiConfig() && !isPublicPath(pathname)) {
    if (isOperatorPath(pathname)) {
      const status = webAuthStatus(request.headers.get("authorization"));
      if (status !== 200) return authFailure(status);
    } else if (accessStatus(request.headers) !== 200) {
      const headers = { "Cache-Control": "no-store" };
      if (pathname.startsWith("/api/")) return Response.json({ detail: "sign in first" }, { status: 401, headers });
      const signIn = request.nextUrl.clone();
      signIn.pathname = "/signin";
      signIn.search = `?next=${encodeURIComponent(pathname + search)}`;
      return NextResponse.redirect(signIn, { status: 303, headers });
    }
  }
  const response = NextResponse.next();
  response.headers.set("Cache-Control", "no-store");
  return response;
}

export const config = { matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"] };

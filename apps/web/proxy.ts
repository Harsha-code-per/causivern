import { NextResponse, type NextRequest } from "next/server";
import { getApiConfig } from "./lib/api";
import { authFailure, isPublicPath, webAuthStatus } from "./lib/web-auth";

export function proxy(request: NextRequest) {
  if (getApiConfig() && !isPublicPath(request.nextUrl.pathname)) {
    const status = webAuthStatus(request.headers.get("authorization"));
    if (status !== 200) return authFailure(status);
  }
  const response = NextResponse.next();
  response.headers.set("Cache-Control", "no-store");
  return response;
}

export const config = { matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"] };

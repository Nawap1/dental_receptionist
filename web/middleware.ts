import { NextRequest, NextResponse } from "next/server";

export function middleware(request: NextRequest) {
  // This demo has no user login. Reject non-loopback hosts, including DNS rebinding.
  if (!/^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/i.test(request.headers.get("host") || "")) {
    return new NextResponse("ClinicLine is available on localhost only.", { status: 403 });
  }
  return NextResponse.next();
}

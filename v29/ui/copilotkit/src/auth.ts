/**
 * Browser-facing auth for the loopback BFF.
 *
 * Two independent gates on every API call:
 *   1. an opaque per-process session token the page receives in its own HTML
 *      (a custom header, so a cross-origin form or img cannot carry it);
 *   2. an exact `Origin` match for requests that carry one, and a required
 *      `Origin` for unsafe methods (CSRF).
 *
 * Identity of the *run* is never taken from the browser: the session token maps
 * to nothing but "this page", and every upstream call uses the server-side
 * principal and control token.
 */

import { createHash, timingSafeEqual } from "node:crypto";

export type GateResult =
  | { ok: true }
  | { ok: false; status: number; code: string; reason: string };

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

function sameToken(left: string, right: string): boolean {
  const a = createHash("sha256").update(left, "utf8").digest();
  const b = createHash("sha256").update(right, "utf8").digest();
  return timingSafeEqual(a, b);
}

export function gate(input: {
  method: string;
  headers: Headers;
  origin: string;
  sessionToken: string;
}): GateResult {
  const origin = input.headers.get("origin");
  if (origin !== null && origin !== input.origin) {
    return { ok: false, status: 403, code: "origin_mismatch", reason: "origin is not this BFF" };
  }
  if (UNSAFE.has(input.method.toUpperCase()) && origin === null) {
    return { ok: false, status: 403, code: "origin_required", reason: "unsafe requests must declare Origin" };
  }
  const header = input.headers.get("x-v29-session");
  if (header === null || !sameToken(header, input.sessionToken)) {
    return { ok: false, status: 401, code: "unauthenticated", reason: "missing or wrong session token" };
  }
  return { ok: true };
}

export function unauthorized(code: string, reason: string): { v: number; ok: false; error: { code: string; status: number; reason: string } } {
  return { v: 1, ok: false, error: { code, status: code === "unauthenticated" ? 401 : 403, reason } };
}

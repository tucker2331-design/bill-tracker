// Address → districts — F3 / queue item P2.
//
// 2026-12-21: this used to call the Census Bureau straight from the browser so the address would never touch our
// infrastructure. It never worked: the Census geocoder sends no CORS header, so every browser blocked the answer and
// the form said "Failed to fetch". The call now goes through our Worker (POST /api/districts, worker/districts.js),
// which uses the address for one Census request and drops it: POST body only (never a URL or a log line), never
// stored, never echoed back. docs/knowledge/district_lookup.md had named this fallback in advance.
//
// The user then CONFIRMS the districts and we persist those numbers, never the address.
import { apiFetch } from "../state/auth";

export interface DistrictLookup {
  house: string | null;
  senate: string | null;
  congress: string | null;
  /** The map vintage the Census used, e.g. "2024". Changing => districts were redrawn. */
  vintage: string | null;
}

/**
 * Look up districts for an address.
 *
 * Throws on failure rather than returning empty districts: "we could not look this up" and "you live in no
 * district" must not be the same value. The caller shows the error and the manual fields stay usable —
 * the lookup is a convenience, never a gate (docs/knowledge/district_lookup.md: fail-open).
 */
export async function lookupDistricts(address: string): Promise<DistrictLookup> {
  const q = address.trim();
  if (!q) throw new Error("Enter an address to look up.");
  const res = await apiFetch("/api/districts", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ address: q }),
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new Error(body?.error || `Lookup failed (HTTP ${res.status}). Pick your districts below.`);
  return {
    house: body?.house ?? null, senate: body?.senate ?? null,
    congress: body?.congress ?? null, vintage: body?.vintage ?? null,
  };
}

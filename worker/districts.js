/**
 * POST /api/districts — address → House / Senate / Congress district, through the Census Bureau geocoder.
 *
 * WHY THIS IS ON THE WORKER (2026-12-21): the first version called the Census from the browser so the address would
 * never touch our infrastructure. That call never worked: geocoding.geo.census.gov sends no
 * Access-Control-Allow-Origin header (checked 2026-12-21 with an Origin header: none returned), so every browser
 * blocked the answer and the form said "Failed to fetch". docs/knowledge/district_lookup.md had already named the
 * fallback: proxy through the Worker, and the address is USED AND DROPPED IN THE SAME REQUEST.
 *
 * THE RULES THIS FILE KEEPS:
 *   - The address comes in a POST body, never a URL, so it never lands in a request log line.
 *   - It is never logged, never written to D1, never echoed back. Errors carry a status code, not the input.
 *   - Only the three district numbers and the map vintage go back to the browser.
 *   - Not an open proxy: one fixed Census endpoint; the only input is a length-capped address string.
 */

export const GEOCODER = "https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress";
export const MAX_ADDRESS = 200;

/** Pull the district number out of a Census geography row, whichever field carries it. */
function numberFrom(row) {
  if (!row) return null;
  for (const k of ["SLDUST", "SLDLST", "CD119", "CD118", "BASENAME"]) {
    const v = row[k];
    if (typeof v === "string" && v.trim()) return v.trim().replace(/^0+(?=\d)/, "");
  }
  return null;
}

/** The 4-digit year in a layer name like "2024 State Legislative Districts - Upper". */
const vintageFrom = (layer) => layer.match(/\b(19|20)\d{2}\b/)?.[0] ?? null;

/** The Census answer → districts. Partial results are returned (a user can fill a gap by hand); none → null. */
export function parseGeocoder(data) {
  const match = data?.result?.addressMatches?.[0];
  if (!match) return null;
  const geos = match.geographies ?? {};
  let house = null, senate = null, congress = null, vintage = null;
  for (const [layer, rows] of Object.entries(geos)) {
    const row = Array.isArray(rows) ? rows[0] : undefined;
    if (/State Legislative Districts?\s*-\s*Lower/i.test(layer)) {
      house = numberFrom(row); vintage ??= vintageFrom(layer);
    } else if (/State Legislative Districts?\s*-\s*Upper/i.test(layer)) {
      senate = numberFrom(row); vintage ??= vintageFrom(layer);
    } else if (/Congressional Districts?/i.test(layer)) {
      congress = numberFrom(row);
    }
  }
  return { house, senate, congress, vintage };
}

/** Returns { status, body }. `fetchFn` is injectable for tests. Never logs or returns the address. */
export async function lookupDistricts(body, fetchFn = fetch) {
  const address = typeof body?.address === "string" ? body.address.trim() : "";
  if (!address) return { status: 400, body: { error: "Enter an address to look up." } };
  if (address.length > MAX_ADDRESS) return { status: 400, body: { error: "That address is too long." } };
  const url = `${GEOCODER}?address=${encodeURIComponent(address)}&benchmark=Public_AR_Current`
    + "&vintage=Current_Current&format=json";
  let res;
  try {
    res = await fetchFn(url, { headers: { accept: "application/json" } });
  } catch {
    // The error text could carry the URL, and the URL carries the address: log the category only.
    console.error("districts_lookup", "API_FAILURE", "census unreachable");
    return { status: 502, body: { error: "The Census lookup is unreachable right now. Enter your districts below.", category: "API_FAILURE" } };
  }
  if (!res.ok) {
    console.error("districts_lookup", "API_FAILURE", `census HTTP ${res.status}`);
    return { status: 502, body: { error: `The Census lookup failed (HTTP ${res.status}). Enter your districts below.`, category: "API_FAILURE" } };
  }
  const data = await res.json().catch(() => undefined);
  if (data === undefined) {
    console.error("districts_lookup", "DATA_ANOMALY", "census answer was not JSON");
    return { status: 502, body: { error: "The Census lookup sent an unreadable answer. Enter your districts below.", category: "DATA_ANOMALY" } };
  }
  const found = parseGeocoder(data);
  if (!found) return { status: 404, body: { error: "No match for that address. Check it, or enter your districts below." } };
  return { status: 200, body: found };
}

/** Native source session IDs are opaque; a PA/CA session must not become a LIS code. */
export function sourceSessionCode(stamped: string, legacyAnnualCode: string | null): string {
  const code = stamped.trim();
  if (code && code.length <= 128 && !Array.from(code).some(c => c.charCodeAt(0) < 32 || c.charCodeAt(0) === 127)) return code;
  if (!code && legacyAnnualCode) return legacyAnnualCode;
  throw new Error(code ? "The source session identifier is invalid" : "The source session identifier is missing");
}

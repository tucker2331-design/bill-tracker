// The first-run gate (F3), as one rule both the app and its regression test use.
//
// Three states for the profile read: undefined = not checked yet (or the read failed), null = no profile, an
// object = the saved profile. The form shows only on a CHECKED read, so it never flashes for people who
// already filled it in and a network hiccup never asks someone to re-enter a profile they have.
//
// Owner 2026-12-21: first AND last name plus House and Senate districts are mandatory. A profile saved before
// that rule (one word for a name, or a missing district) is incomplete, so the form shows once more, prefilled.

export type Profile = Record<string, unknown> | null | undefined;

const filled = (v: unknown) => String(v ?? "").trim() !== "";

export function profileComplete(p: Record<string, unknown>): boolean {
  const name = String(p.display_name ?? "").trim();
  return name.split(/\s+/).length >= 2 && filled(p.district_house) && filled(p.district_senate);
}

export function showFirstRun(signedIn: boolean, profile: Profile): boolean {
  if (!signedIn || profile === undefined) return false;
  return profile === null || !profileComplete(profile);
}

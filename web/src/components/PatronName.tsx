// A bill's patron as every list card writes it (design audit #8, approved 2026-12-20): "First Last D", the name the
// member directory publishes plus their party, linking to their page. Before the directory has loaded, or for a
// patron it does not list, the bill's own patron field is shown as before (surname where the source gives full
// names), so a card never waits on the directory and never shows a blank.
import { useLegislators } from "../data/legislators";
import type { LegislatorsLoad } from "../data/legislators_rules";
import { patronShort } from "../data/legislators_rules";
import { STATE } from "../states";
import { MemberName } from "./MemberName";

function patronListName(id: string, patron: string, dir: LegislatorsLoad | undefined): string {
  const m = dir?.status === "ok" && id ? dir.byId.get(id) : undefined;
  return m ? (m.party ? `${m.name} ${m.party}` : m.name) : patronShort(patron, !!STATE.patronFullNames);
}

export function PatronName({ id, patron, inLink = false }: { id: string; patron: string; inLink?: boolean }) {
  const dir = useLegislators();   // one shared read for every card (data/legislators.ts)
  return <MemberName id={id} name={patronListName(id, patron, dir)} inLink={inLink} />;
}

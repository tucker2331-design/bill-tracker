// A member's name as a link to their legislator page (/legislators/:id) when the bill data carries their id; plain
// text otherwise, never a guessed link (ids are structural: Patron ID, a co-patron's member_id, a roster MemberId).
import { detailPath, linkProps } from "../state/router";

export function MemberName({ id, name }: { id: string; name: string }) {
  if (!id) return <>{name}</>;
  return <a className="lg-name" {...linkProps(detailPath("legislators", id))}>{name}</a>;
}

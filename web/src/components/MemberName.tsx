// A member's name as a link to their legislator page (/legislators/:id) when the bill data carries their id; plain
// text otherwise, never a guessed link (ids are structural: Patron ID, a co-patron's member_id, a roster MemberId).
//
// The name often sits INSIDE something else you can click (a bill box opens the bill; a War Room card or a member
// page's bill row is itself a link). A click on the name goes to the member, not to the thing around it, so the
// click stops here. Inside another link (`inLink`), HTML does not allow a second <a>, so the name is a span with the
// link role: keyboard Enter, a plain click, and cmd/ctrl/middle-click (new tab) all still work.
import { detailPath, linkProps, navigate } from "../state/router";

export function MemberName({ id, name, inLink = false }: { id: string; name: string; inLink?: boolean }) {
  if (!id) return <>{name}</>;
  const href = detailPath("legislators", id);
  if (!inLink) {
    const p = linkProps(href);
    return <a className="lg-name" href={p.href} onClick={(e) => { e.stopPropagation(); p.onClick(e); }}>{name}</a>;
  }
  const go = (e: React.MouseEvent | React.KeyboardEvent, newTab: boolean) => {
    e.preventDefault(); e.stopPropagation();
    if (newTab) window.open(href, "_blank", "noopener"); else navigate(href);
  };
  return (
    <span className="lg-name" role="link" tabIndex={0} data-href={href}
          onClick={(e) => go(e, e.metaKey || e.ctrlKey || e.shiftKey)}
          onAuxClick={(e) => { if (e.button === 1) go(e, true); }}
          onKeyDown={(e) => { if (e.key === "Enter") go(e, e.metaKey || e.ctrlKey); }}>{name}</span>
  );
}

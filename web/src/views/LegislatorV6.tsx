// The legislator page, AS APPROVED (owner, 2026-12-17: v6, artifact PZDNqxWPTBVFgJjD7z6aB4; 2026-12-19: "i want exactly
// how we designed it, not close enough ... we need to ensure 1 to 1 everytime").
//
// This component does not draw the page. It runs the approved file itself: the styles, markup and script come from
// web/approved_designs/legislator_page/<manifest.json "approved": v10.html since 2026-12-21> at build time (vite.config.ts, tools/design_match/approved_port.mjs),
// inside a shadow root so the site's stylesheet and the page's stylesheet cannot touch each other. The member's data
// is the approved page's own data shape, asked for at view time (data/legislator_pages.ts); no member's data is stored
// or shipped. A member with no data gets the older page (views/Legislator.tsx) until the shared builder exists.
// tools/design_match/check.mjs renders this page and the approved file with the same data and fails CI on ONE
// differing pixel.
//
// What the site changes, all behaviour only (nothing drawn differs; listed in docs/workflow/approved_designs.md):
//   - a bill opens the bill's own page (the demo showed a "this opens the bill page" note)
//   - a member name opens that member's page by member id (the demo showed a "this opens their page" note)
//   - "‹ Back" goes back (the demo linked to the drafting artifact); the section bar scrolls inside the page
import { useEffect, useMemo, useRef, useState } from "react";
import { CSS, LIFT_KEYS, MARKUP, WORD_KEYS, run } from "virtual:approved-design/legislator_page";
import type { Bill } from "../data/types";
import { backTarget, detailPath, navigate, warRoomBillPath } from "../state/router";
import { STATE } from "../states";
import { loadLegislatorPage, type V6Load } from "../data/legislator_pages";
import { Legislator } from "./Legislator";

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c] as string));
const billHref = (id: string) => (STATE.features.warroom ? warRoomBillPath(id) : detailPath("bills", id));

type Load = V6Load;

/** `onBare(true)` while the approved page is shown: it brings its own layout, so the site's <main> adds none. */
export function LegislatorV6({ id, bills, onBare }: { id: string; bills: Bill[]; onBare?: (bare: boolean) => void }) {
  const host = useRef<HTMLDivElement>(null);
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const billSet = useMemo(() => new Set(bills.map((b) => b.bill)), [bills]);
  const billIds = useRef(billSet);
  useEffect(() => { billIds.current = billSet; }, [billSet]);

  useEffect(() => {
    let alive = true;
    loadLegislatorPage(id).then((r) => {
      if (!alive) return;
      if (r.status !== "ok") { setLoad(r); return; }
      // every text slot the approved markup has must be in the data: a missing one is a visible error, never a blank
      const text = (r.data.text ?? {}) as Record<string, unknown>;
      const words = (r.data.words ?? {}) as Record<string, unknown>;
      const missing = [
        ...LIFT_KEYS.filter((k) => typeof text[k] !== "string").map((k) => `text ${k}`),
        ...WORD_KEYS.filter((k) => typeof words[k] !== "string").map((k) => `word ${k}`),
      ];
      setLoad(missing.length ? { status: "error", why: `data has no ${missing.join(", ")}` } : r);
    });
    return () => { alive = false; };
  }, [id]);

  useEffect(() => {
    if (load.status !== "ok" || !host.current) return;
    const root = host.current.shadowRoot ?? host.current.attachShadow({ mode: "open" });
    const text = load.data.text as Record<string, string>;
    root.innerHTML = `<style>${CSS}</style>` + LIFT_KEYS.reduce((m, k) => m.split(`{{${k}}}`).join(esc(text[k])), MARKUP);

    // the approved script's `document`: its own elements live in the shadow root; the site header is outside it
    const removers: (() => void)[] = [];
    const doc = {
      getElementById: (x: string) => root.getElementById(x),
      querySelector: (s: string) => root.querySelector(s) ?? document.querySelector(s),
      querySelectorAll: (s: string) => root.querySelectorAll(s),
      addEventListener: (t: string, f: EventListener, o?: AddEventListenerOptions) => {
        root.addEventListener(t, f, o); removers.push(() => root.removeEventListener(t, f, o));
      },
      get documentElement() { return document.documentElement; },
      get body() { return document.body; },
    };
    // the approved script's `window`: the real one, except that its listeners are removed when this page closes
    const win = new Proxy(window, {
      get(t, k) {
        if (k === "addEventListener") return (ty: string, f: EventListener, o?: AddEventListenerOptions) => {
          window.addEventListener(ty, f, o); removers.push(() => window.removeEventListener(ty, f, o));
        };
        const v = Reflect.get(t, k, t);
        return typeof v === "function" ? v.bind(t) : v;
      },
    });

    // site behaviour, ahead of the approved script's own click handler (capture phase on the same root)
    const onClick = (e: Event) => {
      const t = e.target as Element;
      const stop = () => { e.preventDefault(); e.stopPropagation(); };
      const bill = t.closest("[data-bill]") as HTMLElement | null;
      if (bill) {
        stop();
        // "<number>|<session>": only bills the site still shows link (an older HB 2557 is not today's HB 2557)
        const [num, session] = (bill.dataset.bill ?? "").split("|");
        const bid = num.replace(/\s+/g, "");
        // a bill continued into the session under way is listed in the year it was introduced and marked live
        if (opens({ id: num, s: session })) navigate(billHref(bid));
        return;
      }
      const leg = t.closest("[data-leg]") as HTMLElement | null;
      if (leg) { stop(); const route = (leg.dataset.leg ?? "").split("|")[2] ?? ""; if (route.startsWith("/")) navigate(route); return; }
      if (t.closest("#back")) { stop(); const b = backTarget({ kind: "list", entity: "legislators" }); if (b.history) window.history.back(); else navigate(b.href); return; }
      const jump = t.closest("#jump a") as HTMLAnchorElement | null;
      if (jump) { stop(); root.getElementById((jump.getAttribute("href") ?? "").slice(1))?.scrollIntoView(); }
    };
    root.addEventListener("click", onClick, true);
    removers.push(() => root.removeEventListener("click", onClick, true));

    // the session still under way, as the page itself marks it (DATA.carry: one row per session, `open` = so far)
    const carry = ((load.data.DATA as { carry?: { session: string; open?: boolean }[] })?.carry ?? []);
    const current = carry.find((c) => c.open)?.session ?? "";
    const live = new Set(((load.data.BILLS as { id: string; s: string; live?: boolean }[]) ?? []).filter((b) => b.live).map((b) => `${b.id}|${b.s}`));
    // a row is a button only when the site has that bill's page; the approved page draws the rest as plain rows
    const opens = (b: { id: string; s: string }) =>
      (b.s === current || live.has(`${b.id}|${b.s}`)) && billIds.current.has(b.id.replace(/\s+/g, ""));
    const hooks = { opens, route: (x: { id?: string }) => (x && x.id ? detailPath("legislators", x.id) : "") };
    try {
      run(doc, win, load.data, hooks);
    } catch (e) {
      // a data file that does not fit the approved page is a visible failure, never a half-drawn page
      root.innerHTML = `<p style="padding:24px;font:14px system-ui,sans-serif;color:var(--stale)">This member's page could not be shown (${esc((e as Error).message)}).</p>`;
    }
    return () => { removers.forEach((r) => r()); root.innerHTML = ""; };
  }, [load]);

  useEffect(() => { onBare?.(load.status === "ok"); return () => onBare?.(false); }, [load.status, onBare]);
  if (load.status === "error") {
    return <p className="center-msg" style={{ color: "var(--stale)" }}>This member's page could not be shown ({load.why}).</p>;
  }
  if (load.status === "none") return <Legislator id={id} bills={bills} basic={load.why} />;
  if (load.status === "loading") return <p className="center-msg">Loading…</p>;
  return <div ref={host} className="lg-v6" />;
}

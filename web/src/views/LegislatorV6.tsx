// The legislator page, AS APPROVED (owner, 2026-12-17: v6, artifact PZDNqxWPTBVFgJjD7z6aB4; 2026-12-19: "i want exactly
// how we designed it, not close enough ... we need to ensure 1 to 1 everytime").
//
// This component does not draw the page. It runs the approved file itself: the styles, markup and script come from
// web/approved_designs/legislator_page/v6.html at build time (vite.config.ts, tools/design_match/approved_port.mjs),
// inside a shadow root so the site's stylesheet and the page's stylesheet cannot touch each other. The member's data
// is the approved page's own data shape, one file per member (web/legislator_pages/<st>/<id>.json).
// tools/design_match/check.mjs renders this page and the approved file with the same data and fails CI on ONE
// differing pixel.
//
// What the site changes, all behaviour only (nothing drawn differs; listed in docs/workflow/approved_designs.md):
//   - a bill opens the bill's own page (the demo showed a "this opens the bill page" note)
//   - a member name opens that member's page by member id (the demo showed a "this opens their page" note)
//   - "‹ Back" goes back (the demo linked to the drafting artifact); the section bar scrolls inside the page
import { useEffect, useMemo, useRef, useState } from "react";
import { CSS, LIFT_KEYS, MARKUP, run } from "virtual:approved-design/legislator_page";
import type { Bill } from "../data/types";
import { detailPath, navigate, tabPath, warRoomBillPath } from "../state/router";
import { STATE } from "../states";

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c] as string));
const billHref = (id: string) => (STATE.features.warroom ? warRoomBillPath(id) : detailPath("bills", id));

type Load = { status: "loading" } | { status: "ok"; data: Record<string, unknown> } | { status: "error"; why: string };

export function LegislatorV6({ id, bills }: { id: string; bills: Bill[] }) {
  const host = useRef<HTMLDivElement>(null);
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const billSet = useMemo(() => new Set(bills.map((b) => b.bill)), [bills]);
  const billIds = useRef(billSet);
  useEffect(() => { billIds.current = billSet; }, [billSet]);

  useEffect(() => {
    let alive = true;
    fetch(`/legislator_pages/${encodeURIComponent(id)}.json`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((data: Record<string, unknown>) => {
        // every text slot the approved markup has must be in the file: a missing one is a visible error, never a blank
        const text = (data.text ?? {}) as Record<string, unknown>;
        const missing = LIFT_KEYS.filter((k) => typeof text[k] !== "string");
        if (alive) setLoad(missing.length ? { status: "error", why: `data file has no text for ${missing.join(", ")}` } : { status: "ok", data });
      })
      .catch((e: Error) => { if (alive) setLoad({ status: "error", why: e.message }); });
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
        // "<number>|<session>": only THIS session's bills are on the site (an older HB 2557 is not today's HB 2557)
        const [num, session] = (bill.dataset.bill ?? "").split("|");
        const bid = num.replace(/\s+/g, "");
        if (session === current && billIds.current.has(bid)) navigate(billHref(bid));
        return;
      }
      const leg = t.closest("[data-leg]") as HTMLElement | null;
      if (leg) { stop(); const route = (leg.dataset.leg ?? "").split("|")[2] ?? ""; if (route.startsWith("/")) navigate(route); return; }
      if (t.closest("#back")) { stop(); if (window.history.length > 1) window.history.back(); else navigate(tabPath("warroom")); return; }
      const jump = t.closest("#jump a") as HTMLAnchorElement | null;
      if (jump) { stop(); root.getElementById((jump.getAttribute("href") ?? "").slice(1))?.scrollIntoView(); }
    };
    root.addEventListener("click", onClick, true);
    removers.push(() => root.removeEventListener("click", onClick, true));

    // the session still under way, as the page itself marks it (DATA.carry: one row per session, `open` = so far)
    const carry = ((load.data.DATA as { carry?: { session: string; open?: boolean }[] })?.carry ?? []);
    const current = carry.find((c) => c.open)?.session ?? "";
    const hooks = { route: (x: { id?: string }) => (x && x.id ? detailPath("legislators", x.id) : "") };
    try {
      run(doc, win, load.data, hooks);
    } catch (e) {
      // a data file that does not fit the approved page is a visible failure, never a half-drawn page
      root.innerHTML = `<p style="padding:24px;font:14px system-ui,sans-serif;color:#A6AFB4">This member's page could not be shown (${esc((e as Error).message)}).</p>`;
    }
    return () => { removers.forEach((r) => r()); root.innerHTML = ""; };
  }, [load]);

  if (load.status === "error") {
    return <p className="center-msg">This member's page could not be shown ({load.why}).</p>;
  }
  return <div ref={host} className="lg-v6" />;
}

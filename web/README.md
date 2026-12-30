# Bill Tracker: the site

A single-page site (React + Vite + TypeScript) with a small server in front, for people who lobby for themselves. Built toward
the locked product vision (`docs/ideas/product_vision.md`): one dataset, several views of it, a global
Tracking↔full-GA switch, and a trust layer that never pretends to know.

## How it gets data
`bill_tracker.py` writes the `Bill_Tracker` tab of the state's Google Sheet. The site reads it through its own server,
`GET /api/sheet` (`worker/sheets.js`), behind sign-in and the team list (owner, 2026-09-28: "i need the whole thing gate kept").
It never reads the sheet from the browser. Row 1, cell **AA1**, holds the summary the Health page and the header use.
Each state is the same code built with `VITE_STATE`, with its own sheet, server and database: `docs/workflow/how_do_i.md`.

## Views
- **Today** — the what's-new feed (full day, paged), an outcome summary, and a "next up" strip.
- **Timeline** — the crossover-lane pipeline: Senate above the centerline, House below; a bill
  literally crosses at crossover. Counts per side per stage; click a count to drill into the bills.
- **Calendar** — committee meetings, their agendas and what happened there.
- **War Room** — the team's bills, and one bill's votes, members and contacts.
- **Legislators** — each member's page.
- **Search** — faceted: search box + stacking filter chips, reusing the one bill-box component.
- **Health** — the operator trust signals (completeness, freshness, outcome derivation, patron coverage).

The bill card (every fact tied to its source + the recovered pin) is the component reused everywhere.

## Develop / build
```bash
cd web
npm install            # if the sandbox npm cache errors: npm install --cache .npm-cache
npm run dev            # local dev server (Vite)
npm run build          # type-check + production build → dist/
npm run preview        # serve the built dist/
```

## Deploy
Cloudflare Workers, one per state. How, and which pushes rebuild a site: `docs/workflow/deploy_cloudflare_pages.md`.

## Where things are saved
A person's stars are kept in their own browser (`src/state/tracking.ts`). Team positions and contacts are saved for the whole team, by
the server in `worker/`, in the state's database. What is built and what is next: `docs/ideas/idea_list.md`.

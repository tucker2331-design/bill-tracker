// Members whose legislator page data file is in this build (web/legislator_pages/<st>/<id>.json, baked in by
// vite.config.ts). These members get the approved page (views/LegislatorV6.tsx); everyone else the older page.
import { MEMBERS } from "virtual:legislator-pages";

export const V6_MEMBERS: ReadonlySet<string> = new Set(MEMBERS);

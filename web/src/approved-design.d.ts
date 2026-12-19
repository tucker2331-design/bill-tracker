// The approved legislator page, generated at build time from web/approved_designs/legislator_page/ (vite.config.ts).
declare module "virtual:approved-design/legislator_page" {
  export const CSS: string;
  export const MARKUP: string;
  /** Markup slots ({{key}}) filled from the member data file's `text`. */
  export const LIFT_KEYS: string[];
  /** The approved page's own script: `document` = the page's shadow root (adapted), `window` = a tracked window. */
  export function run(document: unknown, window: unknown, page: unknown, site: unknown): void;
}
// Member ids that have a legislator page data file in this state's build.
declare module "virtual:legislator-pages" {
  export const MEMBERS: string[];
}

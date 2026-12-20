// The approved legislator page, generated at build time from web/approved_designs/legislator_page/ (vite.config.ts).
declare module "virtual:approved-design/legislator_page" {
  export const CSS: string;
  export const MARKUP: string;
  /** Markup slots ({{key}}) filled from the member data file's `text`. */
  export const LIFT_KEYS: string[];
  /** The state/chamber words ("House District", "township") the script reads from the member data file's `words`. */
  export const WORD_KEYS: string[];
  /** The approved page's own script: `document` = the page's shadow root (adapted), `window` = a tracked window. */
  export function run(document: unknown, window: unknown, page: unknown, site: unknown): void;
}

// What the top bar says about how often the data updates, and when a clock turns red (owner 2026-12-17: "rn data is
// close to 24hr old ... it should show somewhere in the top right ... so if its on a 24hr update cycle the 18hr stale
// data doesnt look bad, also ofc that status ... should change dynamically").
//
// Pure rules, no build-time globals, so web/src/data/__tests__/speed.regression.mjs can run the real TypeScript. The
// speed itself is the per-state switch in cadence_profiles.json (read by data/speed.ts); changing that one word and
// merging rebuilds the site, so the label and the red line follow the switch with no second edit.

/** The words beside the clocks, one per speed. Plain hours a volunteer can hold the clock against. */
export const SPEED_WORDS: Record<string, string> = {
  daily: "updates daily",
  "4h": "updates every 4 hr",
  slow: "updates every 6 hr",
  fast: "updates with meetings",
  instant: "updates every 15 min",
};

/** The longer explanation on hover. */
export const SPEED_DETAIL: Record<string, string> = {
  daily: "This site checks for new data once a day, so data up to a day old is normal.",
  "4h": "This site checks for new data every 4 hours.",
  slow: "This site checks for new data every 6 hours.",
  fast: "This site checks every 15 minutes while committees meet, about hourly when meetings are coming up, and every 3-6 hours otherwise.",
  instant: "This site checks for new data every 15 minutes.",
};

/** Words for a speed; an unknown word is shown as itself, never silently relabelled. */
export const speedWords = (speed: string): string => SPEED_WORDS[speed] ?? `updates: ${speed}`;

/**
 * When does a clock turn red? At the speed switch's own freshness limit (1.25 × its interval + overnight quiet hours,
 * data/speed.ts speedLimitHours). With no fixed promise ("fast") it falls back to the site's flat limit. A daily site
 * whose data is 18 hours old is on time; the old flat 12-hour rule painted it red.
 */
export const staleAfterHours = (speedLimit: number | null, flatLimit: number): number => speedLimit ?? flatLimit;

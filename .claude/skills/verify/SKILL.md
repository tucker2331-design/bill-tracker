---
name: verify
description: Open the real site signed in and use the change before calling it done. Use after any change under web/ or worker/, and before saying a site change works.
---

# Verify a site change

Tests passing is not the same as the site working. This opens the built site behind the real Worker code, signed in as a
made-up person, reading the live sheet. It deploys nothing and writes nothing live.

1. Build the state you changed (from the repo root; the first time, `npm ci --prefix web`):

   | State | Build | Folder |
   |---|---|---|
   | VA | `npm run build --prefix web` | `web/dist` |
   | PA | `VITE_STATE=PA npm run build --prefix web -- --outDir dist-pa` | `web/dist-pa` |
   | CA | `VITE_STATE=CA npm run build --prefix web -- --outDir dist-ca` | `web/dist-ca` |

2. Open every main page at desktop and phone width (about 20 seconds):
   `node tools/verify_site/run.mjs --state VA --dist web/dist --out <scratch folder>`
   Add `--pages /war-room,/bills/SB838` for the pages you touched. Shared code: check every state it reaches.
3. **Use the thing you changed.** Write a small steps file that does what a lobbyist would do and throws if the result is
   wrong, then add `--steps <file>`:
   ```js
   export default async ({ page, base, shot }) => {
     await page.goto(base + "/war-room", { waitUntil: "networkidle" });
     await page.getByText("Supporting").first().click();
     await shot("supporting");
   };
   ```
4. **Look at the screenshots**, at desktop and phone width, against the approved demo if there is one. The script finds
   crashes, failed requests, sideways scrolling and blank pages. It cannot see a page that is wrong or ugly.
5. Report what you opened, what you did and what you saw. If something could not be checked, say which part.

What it does not cover: Google sign-in itself, Slack, saved team data from the live database, and the deployed copy
(the site probe in the guard run checks that).

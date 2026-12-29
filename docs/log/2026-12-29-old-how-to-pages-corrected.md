## [2026-12-29] cleanup | Old how-to pages corrected, and a safe way to skip needless site builds
Third pass of the "organizing" job, starting with the oldest instructions. No site or scheduled job changed. The check that asks "is the live site up to date?" was made stricter.
- **Decided:** none
- **Learned:** an April page and its script still told the reader to open about 2,000 Virginia pages eight at a time, far past our limit; the script now refuses, [[knowledge/lis_dom_scraping]]. The publishing page described a setup we no longer use, and its main step would have dropped sign-in and team data, [[workflow/deploy_cloudflare_pages]]. The alerts page called Slack unconnected and used old job names, [[architecture/alerting]]
  The live-site check could miss a merged change that never got built: 2 of the last 5 site changes would have been invisible to it. Fixed and planted, [[architecture/site_probe]], [[failures/bugs/2026-12-29-live-check-missed-late-merges]]
- **Ideas:** none
- **Left over:** only 5 of 45 merges changed a site, yet nearly every push rebuilt them and held Virginia's up; the repo half is done, and two Cloudflare settings wait on the owner, [[workflow/deploy_cloudflare_pages]]

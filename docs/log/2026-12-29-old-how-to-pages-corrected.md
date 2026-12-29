## [2026-12-29] cleanup | Old how-to pages no longer give steps that would do harm
Third pass of the "organizing" job, starting with the oldest instructions. No site, scheduled job or alarm changed.
- **Decided:** none
- **Learned:** an April page and its script still told the reader to open about 2,000 Virginia pages eight at a time, far past our limit; the script now refuses, [[knowledge/lis_dom_scraping]]. The publishing page described a setup we no longer use, and its main step would have dropped sign-in and team data, [[workflow/deploy_cloudflare_pages]]. The alerts page called Slack unconnected and used old job names, [[architecture/alerting]]
- **Ideas:** none
- **Left over:** only 5 of 45 merges changed a site, yet nearly every push rebuilt them and held Virginia's up; the fix is two Cloudflare settings, proposed, [[workflow/deploy_cloudflare_pages]]

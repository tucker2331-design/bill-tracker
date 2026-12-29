## [2026-12-29] ops | California's failing test builds are switched off
Changed one Cloudflare setting in the owner's own Chrome, after they signed in: `bill-tracker-ca` no longer builds unmerged branches. Checked after a reload; its production builds from `main` are still on. Nothing else in the account was changed.
- **Decided:** the owner asked for this to be done for them in their browser ("you have the extension to do it yourself"), [[workflow/deploy_cloudflare_pages]]
- **Learned:** where the setting lives now, and that Build watch paths exists on all three sites with Include `*` and nothing in Exclude, [[workflow/deploy_cloudflare_pages]]
- **Ideas:** none
- **Left over:** the skip list for notes-only changes, which needs the owner's yes, [[workflow/deploy_cloudflare_pages]]

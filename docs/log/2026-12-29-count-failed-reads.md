## [2026-12-29] build | Failed page reads are counted, so a fix can be shown to work
Until now a read that failed on a visitor's screen was recorded nowhere. Our server now counts every sheet read and every failure, and the page reports the failures the server never saw. Nothing on screen changes. No person, bill or address is stored.
- **Decided:** the owner, on messages about failures: "how about it doesnt break in the first place". Count first, then fix, then compare. The totals are in each site's `/api/health` as `reads_24h` (`worker/trouble.js`), [[architecture/site_probe]]
- **Learned:** Virginia's and Pennsylvania's sites read their sheets without a Google key; California's has one (`sheet_auth_configured`, read 2026-12-29). 60 of 60 one-cell reads worked from outside, so the real rate is still unknown, [[architecture/site_probe]]
- **Ideas:** none
- **Left over:** quiet retries, a kept copy and the Health row come next, [[architecture/site_probe]]

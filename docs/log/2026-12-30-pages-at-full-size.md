## [2026-12-30] audit | The pages at a session's full size
Ran the sites on the saved 2026 Virginia bills (8 MB) and Pennsylvania's (14.5 MB), on a normal computer and slowed four times to stand for a phone. One fault: the page froze at every update while it read the list. Fixed in `no_freeze_at_updates.patch`, with the numbers on its bug page.
- **Decided:** wait until after January 13, since it isn't felt before the lists are long ([[state/fixes_waiting]])
- **Learned:** a full read is 0.7 MB (Virginia) and 1.3 MB (Pennsylvania) when compressed. One visible page left open asks our server about 110 times an hour (two update checks every 90 seconds, team positions every two minutes), so Cloudflare's 100,000 free requests a day cover roughly 90 pages open ten hours a day across all sites; contact logs and starred bills come on top until `contact_counts.patch` is in ([[state/fixes_waiting]])
- **Ideas:** if many teams join, one request could answer both update checks, about a third fewer ([[state/fixes_waiting]])
- **Left over:** none

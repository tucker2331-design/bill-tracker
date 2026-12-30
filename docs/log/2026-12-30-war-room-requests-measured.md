## [2026-12-30] check | How much of Cloudflare's daily allowance one open tab uses
Counted requests on the real site code with 200 starred bills still live.
- **Decided:** none
- **Learned:** the War Room used about 6,000 requests an hour per tab, against a free limit of 100,000 a day for the whole account. The fix is built and waits, with its measurements in its own bug page: [[state/fixes_waiting]]
- **Ideas:** none
- **Left over:** nothing warns us when a day nears the limit, which the owner asked for on 2026-07-16 ([[ideas/war_room_scoping]], the usage canary); it needs a read-only Cloudflare key, which is the owner's to make: [[state/fixes_waiting]]

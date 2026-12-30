## [2026-12-30] build | The Members lists no longer describe our own trouble to visitors
Seven reasons and four read failures used to be explained on the page in red. The page now keeps only facts about the bill; which trouble it was goes to Slack.
- **Decided:** the owner, 2026-12-29: "why are you crafting messages to tell us the site is broken? how about it doesnt break in the first place", [[architecture/war_room_lists]]
- **Learned:** where a list can't be read, the page draws no Members line, because "no forecast" would be a guess, [[architecture/war_room_lists]]
- **Ideas:** none
- **Left over:** count unreadable rows and a missing reasons cell in our own alarm once the page-failure count is live, and correct the accuracy figures after the forecast fix, [[architecture/war_room_lists]]

## [2026-12-30] test | The Members lists' accuracy, with two leaking inputs fixed
Right 4,370 of 4,759 times within 3 days of a vote (91.8%), not 95%. A third leak was found the same day, so even this is not final.
- **Decided:** no figure is quoted until the third fix is in, [[architecture/war_room_lists]]
- **Learned:** the new check for inputs that give results away rings on ordinary weeks early in a session, and not because the session is unfinished, [[architecture/war_room_lists]]
- **Ideas:** none
- **Left over:** split that check, merge the third fix, rerun the three days, [[architecture/war_room_lists]]

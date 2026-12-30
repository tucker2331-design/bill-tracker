## [2026-12-30] One source that didn't answer stopped a restore another source could have done
Labels: ALL · bills · lost · review
**What (PR 449, before it shipped):** putting back a saved tab looks in the state's own sheet, then in Google's older versions. If the list of versions couldn't be read, the whole restore stopped, even with a good copy already in hand. The same was true the other way round (a state's sheet that can't be opened), and a lost list of saved tabs blocked copies whose own name proves them.
**Why it was missed:** the planted faults damaged the data, never the way to it.
**Rule of thumb:** in a recovery tool every source is allowed to fail. Say so, go on to the next, and stop only when none is left.

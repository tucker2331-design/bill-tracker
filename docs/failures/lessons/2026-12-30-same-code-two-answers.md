## [2026-12-30] The same forecast code gave two answers on two computers
Labels: VA · research · assumed · looking

Two trial runs of the War Room replay on the same code called 13,035 and 13,075 votes. The inputs differed only in their last digits (about the 15th, and the 7th for word scores kept at half precision), because computers add numbers in different orders; a tree's cut that sits exactly on a value turns that into another branch.
In December we had put a 26-call gap down to a library version, "not proven", and moved on. The page's check that a run matches the locked figure would have rung for nothing, every time.
**Fix.** Full precision throughout and every input rounded to six decimals in one place (`first_vote.STEADY`). Three set-ups that used to differ now give the same 31.7 million values.
**Rule.** Before locking an expected figure, get it twice, on two machines. A small unexplained gap is a finding, not noise.

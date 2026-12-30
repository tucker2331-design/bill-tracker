## [2026-12-30] fix | Old invite links stop working for someone an admin turned away
Found by reading the team code. A second thread read the fix before release and found one more door: an admin moved back to plain member kept working links. The bill class fix that was written with it went live on its own, in pull request 442.
- **Decided:** none
- **Learned:** a link made before a removal is refused, links stop with their maker's admin rights, and the two browser tests nobody ran now run on every change, [[architecture/verification_durability]]
- **Ideas:** none
- **Left over:** none

## [2026-12-30] feature | Every Approve is said in Slack, and the merge lock's setup is shorter for the owner
A thread using the owner's browser could press Approve as them, and the lock can't tell. Each press now goes to Slack before it counts. The setup steps were checked on GitHub's real pages.
- **Decided:** a thread does the clicking once the owner says yes; the identity check, the key and Approve stay theirs. No thread presses Approve or answers an identity check (the coordinator's line): [[workflow/merge_lock]]
- **Learned:** GitHub asks for an emailed identity check before the page that makes an app: [[workflow/merge_lock]]
- **Ideas:** none
- **Left over:** the owner's yes to the setup, the last three attacks, switching on: [[workflow/merge_lock]]

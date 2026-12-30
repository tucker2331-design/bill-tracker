# Review rules

Read by whoever reviews a pull request here, person or tool. Report what would hurt a lobbyist or the data; skip style.

1. **Wrong or hidden data.** A row dropped, a guess shown as fact, a failure that looks like "nothing happened". Missing
   data must say it is missing.
2. **Not approved.** A visible change with no approved demo (`docs/workflow/approved_designs.md`).
3. **Weakened checks.** A change that edits, skips or loosens the check that judges it.
4. **Private data.** Team positions or notes readable without the team gate; private people's names, emails, or any key in the repo or logs.
5. **One state leaking into another.** Virginia-only assumptions in shared code.
6. **Outside sources.** More requests to LIS or another source than `docs/knowledge/lis_api_safety.md` allows.

Every finding needs the input that triggers it and what goes wrong. The final version is always reviewed, however many rounds that takes; if round three still finds new faults, the builder simplifies the design instead of patching.

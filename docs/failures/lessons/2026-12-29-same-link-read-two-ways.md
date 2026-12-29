## [2026-12-29] Two checks read the same link from different places
**Codex, PR 423, before it merged.** A log page in `docs/log/` may link with a path relative to itself. The link check read it from the page's own folder, but the receipt check still read every link as if it stood in `docs/log.md`, so a correct
entry would have been refused with "names no page". **Rule:** when something moves to a new place, every reader of it needs the new place, not only the first one found; pass the location along instead of typing it in.

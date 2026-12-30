## [2026-12-30] One missed read of Google's sign-in left no way in until the page was reloaded
Labels: ALL · team · stale · looking

**What was wrong.** Google's button is a script. If it missed once, for example a laptop waking before its network, the page said sign-in was unavailable and never asked again, even after the network came back.
**Fix.** It is asked for up to three times over three seconds. If it still fails, it is asked for again when the network returns or the person comes back to the tab, and the button replaces the message (`web/src/state/auth.ts`). Where an extension blocks Google, the same message shows, three seconds later than before.
**Checked.** On the built site with the script blocked once, and for five seconds: before, no button either time; after, a button both times.

## [2026-12-29] fix | Virginia's calendar keeps its bill actions, and can't lose one quietly
LIS's history file stopped in July, so the calendar takes the actions it lacks from the list the bill job already keeps. Held to the owner's test ("cover up a potentially important signal" or "a 100% solution"): six ways it could still have looked fine were closed.
- **Decided:** none by the owner beyond "apply them and get it done"; shipped on [[testing/va_two_sources]]
- **Learned:** one empty floor day is always a fault (156 chamber-days, none empty); House committee agendas have been read as empty all along, [[state/open_anti_patterns]] #29
- **Ideas:** none
- **Left over:** reading the House agendas, [[state/open_anti_patterns]] #29

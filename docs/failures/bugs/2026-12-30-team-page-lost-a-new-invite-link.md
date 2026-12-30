## [2026-12-30] One failed read took away an invite link that is shown only once
Labels: ALL · site · slip · looking
**What was wrong.** After making an invite link the Team page reads the team again. If that read failed, the whole page became "Couldn't load the team", and the new link went with it.
**Fix.** The list and the link stay, with the same words above them.
**With it.** A contact logged from a page left open overnight was dated the day before; the form now takes today's date when it is opened.
**Checked.** On the built site with that one read failing: the link was gone before, and stays after.

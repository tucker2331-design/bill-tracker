// The source sentences every page shows (design audit #12), written ONCE from the state's config so no page states
// a source of its own and no state needs its own copy (Standard #6). Plain words for a volunteer, not an engineer.
import { STATE } from "../states";
import type { Src } from "../components/Sources";

const PUB = STATE.sourceLongName;
const SRC = STATE.sourceName;

export const SOURCES = {
  bills: { label: "Bills", text: `Status, history, patrons and committees come from ${PUB}. The site re-reads them on its own schedule; the header says how old the copy is.` },
  feed: { label: "What's new", text: `Each bill's latest action on that day, from ${PUB}'s bill history. The time is the start of the meeting the action happened in, from the meeting schedule; an action that happens outside a meeting (a referral, a printing) shows "—".` },
  meetings: { label: "Meetings", text: STATE.calendarNote || `Committee meetings and floor sessions come from ${PUB}'s meeting schedule, with the bills each one lists.` },
  pipeline: { label: "The pipeline", text: `Every bill counted by where it stands now, from ${PUB}'s status for each bill.` },
  members: { label: "Members", text: `Patron names and parties come from the member list (Open States people, matched to each bill's patron by the seat they held). Before it loads, a card shows the name as the bill gives it.` },
  team: { label: "Your team", text: `Positions and contacts are your team's own entries, saved for your team only; they are not from ${SRC}.` },
} satisfies Record<string, Src>;

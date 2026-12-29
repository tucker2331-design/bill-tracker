// The meeting schedule, read one way by every screen that shows it (Today, Calendar, War Room, a bill's next meeting).
// A failed read is tried again while the screen is open, and never replaces a schedule already on screen.
import { useEffect, useRef, useState } from "react";
import { STATE } from "../states";
import { loadCalendar, type CalendarData } from "../data/calendar";
import { keepAsking } from "../data/retry";

/** `cal` = the last good read; `error` = why the newest read failed, null once one works; `retry` asks again now. */
export interface CalendarRead { cal: CalendarData | null; error: string | null; retry: () => void }

export function useCalendar(refresh: number): CalendarRead {
  const [read, setRead] = useState<{ cal: CalendarData | null; error: string | null }>({ cal: null, error: null });
  const ask = useRef<() => void>(() => {});
  useEffect(() => {
    if (!STATE.features.calendar) return;   // this state's site has no calendar: nothing to read
    const asking = keepAsking(loadCalendar, (cal) => setRead({ cal, error: null }),
      (error) => { console.warn("calendar read failed; trying again", error); setRead((was) => ({ cal: was.cal, error })); });
    const back = () => { if (document.visibilityState === "visible") asking.now(); };
    ask.current = asking.now;
    window.addEventListener("online", back); window.addEventListener("focus", back);
    return () => { asking.stop(); window.removeEventListener("online", back); window.removeEventListener("focus", back); };
  }, [refresh]);
  const [retry] = useState(() => () => ask.current());
  return { ...read, retry };
}

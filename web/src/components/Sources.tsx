// Where every number comes from, drawn one way on every page (design audit #12, approved 2026-12-20; the approved
// legislator page's pattern). Desktop: an (i) beside each section label opens that section's source, and one
// "Sources" line sits at the foot of the page. Phones: no (i) buttons; every source sits in one drop-down at the
// bottom (owner: "Remove the eyes entirely … just leave it all in the drop down"). The switch is CSS (640px).
import { useRef } from "react";

export type Src = { label: string; text: string };

/** The (i) beside a section label. Hidden on phones, where the foot drop-down carries the same text. */
export function Info({ src }: { src: Src }) {
  const ref = useRef<HTMLDialogElement>(null);
  return (
    <>
      <button type="button" className="ib" aria-label={`Where ${src.label.toLowerCase()} comes from`}
              onClick={(e) => { e.stopPropagation(); ref.current?.showModal(); }}>i</button>
      <dialog ref={ref} className="pop" onClick={(e) => { e.stopPropagation(); if (e.target === ref.current) ref.current?.close(); }}>
        <div className="pop-b">
          <h4>{src.label}</h4>
          <p>{src.text}</p>
          <button type="button" className="done" onClick={() => ref.current?.close()}>Done</button>
        </div>
      </dialog>
    </>
  );
}

/** The foot of a page: one "Sources" line on desktop, one drop-down with every source on phones. */
export function SourcesFoot({ items }: { items: Src[] }) {
  return (
    <footer className="srcs">
      <p className="src-line"><b>Sources.</b> {items.map((s) => `${s.label}: ${s.text}`).join(" ")}</p>
      <details className="src-drop">
        <summary>Sources</summary>
        {items.map((s) => <p key={s.label}><b>{s.label}.</b> {s.text}</p>)}
      </details>
    </footer>
  );
}

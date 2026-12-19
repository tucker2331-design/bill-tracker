// The legislator page's District section (v6 design, artifact PZDNqxWPTBVFgJjD7z6aB4; built 2026-12-19). Every
// number is the census file for this state's chamber (data/district_facts.ts), matched to the member by chamber and
// district number. Not yet from the design: shading the map by neighborhood (census tracts) and pinning places on it;
// those need tract-level files per district, a later step (docs/ideas/legislator_portfolio.md).
import { useEffect, useMemo, useState } from "react";
import {
  bordering, centroid, chamberFile, districtKey, findDistrict, gaps, labelPoint, loadDistricts, overlaps, pathBox, viewAround,
  type DistrictLoad, type Gap,
} from "../data/district_facts";
import type { Legislator as Member } from "../data/legislators";
import { detailPath, linkProps } from "../state/router";
import { STATE, chamberLabel } from "../states";

const SHOWN = 5;
const F = (n: number) => n.toLocaleString("en-US");
const P = (x: number | null) => (x == null ? "—" : `${(100 * x).toFixed(1)}%`);
const plural = (n: number, one: string, many: string) => `${F(n)} ${n === 1 ? one : many}`;
const money = (v: number) => (v >= 250000 ? "$250,000+" : `$${F(v)}`);   // the census caps medians at 250,000+
/** "House" -> "HD", "Senate" -> "SD", California's "Assembly" -> "AD": from the label the state shows. */
const short = (c: "House" | "Senate") => `${chamberLabel(c).charAt(0)}D`;

function useDistricts(chamber: "lower" | "upper" | null): DistrictLoad | undefined {
  const [res, setRes] = useState<DistrictLoad | undefined>(undefined);
  useEffect(() => {
    if (!chamber) return;
    let alive = true;
    loadDistricts(chamber).then((r) => { if (alive) setRes(r); });
    return () => { alive = false; };
  }, [chamber]);
  return res;
}

export function DistrictSection({ me, directory }: { me: Member; directory: Member[] }) {
  const ch = me.chamber === "House" || me.chamber === "Senate" ? me.chamber : null;
  const load = useDistricts(ch ? chamberFile(ch) : null);
  const [all, setAll] = useState(false);
  // serving members by chamber and district number, to name the neighbors and the other chamber's overlap
  const seat = useMemo(() => {
    const m = new Map<string, Member>();
    for (const l of directory) if (l.serving && l.district) m.set(`${l.chamber}|${districtKey(l.district)}`, l);
    return m;
  }, [directory]);

  if (!ch || !me.district) return null;
  const title = <h2 id="lg-h-district">District</h2>;
  if (!load) return <section className="lg-sec" aria-labelledby="lg-h-district">{title}<p className="muted">Loading…</p></section>;
  if (load.status !== "ok") {
    return (
      <section className="lg-sec" aria-labelledby="lg-h-district">{title}
        <p className="muted">District facts are not available for {STATE.name} yet.</p>
      </section>
    );
  }
  const file = load.file;
  const hit = findDistrict(file, me.district);
  if (!hit) {
    return (
      <section className="lg-sec" aria-labelledby="lg-h-district">{title}
        <p className="muted">{chamberLabel(ch)} district {me.district} is not in the census district file ({file.source.split(";")[0]}).</p>
      </section>
    );
  }
  const [code, row] = hit;
  const other: "House" | "Senate" = ch === "House" ? "Senate" : "House";
  const g = gaps(file, row);
  const rows = all ? g : g.slice(0, SHOWN);
  const inc = row.median_income;
  const place = (list: [string, boolean][]) => list.map(([n, whole]) => (whole ? n : `${n} (part)`)).join(", ") || "—";

  return (
    <section className="lg-sec" aria-labelledby="lg-h-district">
      {title}
      <div className="lg-cols even">
        <div>
          <DistrictMap file={file} code={code} ch={ch} seat={seat} />
          <h3 className="h lg-h-gap">In the district</h3>
          <div className="metarow"><span className="k">Residents</span><span>{F(row.people)}</span></div>
          <div className="metarow"><span className="k">Median household income</span>
            <span>{inc.value == null ? "—" : money(inc.value)}{inc.value != null && inc.value < 250000 && <span className="muted"> ± ${F(inc.moe)}</span>}
              {file.statewide.median_income.value != null && <span className="lg-cmp muted">{STATE.name} {money(file.statewide.median_income.value)}</span>}</span></div>
          <div className="metarow"><span className="k">Counties</span><span>{place(row.counties)}</span></div>
          <div className="metarow"><span className="k">School districts</span><span>{place(row.schools)}</span></div>
          <div className="metarow"><span className="k">Places</span>
            <span>{plural(row.places.schools, "public school", "public schools")} · {plural(row.places.nursing_homes, "nursing home", "nursing homes")}
              {row.places.nursing_homes > 0 && <span className="muted"> ({F(row.places.nursing_home_beds)} beds)</span>} · {plural(row.places.hospitals, "hospital", "hospitals")}</span></div>
          {row.overlap.length > 0 && (
            <div className="metarow"><span className="k">{chamberLabel(other)} overlap</span>
              <span className="lg-ov">{row.overlap.map(([d, n]) => (
                <span key={d}><Seat ch={other} d={d} seat={seat} /><span className="muted"> · {F(n)} shared</span></span>
              ))}</span></div>
          )}
          <p className="lg-foot">Places are counted inside the district's lines (NCES public schools, CMS nursing homes and hospitals)
            {file.hospitals_not_placed > 0 ? `; ${plural(file.hospitals_not_placed, "hospital", "hospitals")} in ${STATE.name} could not be placed (no address match, and the ZIP code spans districts) and ${file.hospitals_not_placed === 1 ? "is" : "are"} not counted` : ""}.
            {row.overlap.length > 0 && <> Overlap: residents shared with each {chamberLabel(other)} district, estimated from census tracts.</>}</p>
        </div>
        <div>
          <h3 className="h">Biggest differences from {STATE.name}</h3>
          <table className="hx-ptab lg-gaps">
            <thead><tr><th>Measure</th><th className="r">District</th><th className="r">{STATE.code}</th></tr></thead>
            <tbody>{rows.map((x) => <GapRow key={x.k} g={x} />)}</tbody>
          </table>
          {g.length > SHOWN && (
            <button type="button" className="gtoggle" onClick={() => setAll(!all)} aria-expanded={all}>
              {all ? "Show fewer" : `Show all ${g.length}`}
            </button>
          )}
          <p className="lg-foot">Census ACS 2020–24. Sorted by how far the district is from the state, either way. Each share uses
            its own base (children for child poverty, households for SNAP). "Rough": the census's own error on the number is more than
            30% of it (a margin of error above about half the number), the census rule for an estimate to use with care.</p>
        </div>
      </div>
    </section>
  );
}

/** "SD 10 · Luther Cifers R", the name a link to that member's page; the district alone when no one serving holds it. */
function Seat({ ch, d, seat }: { ch: "House" | "Senate"; d: string; seat: Map<string, Member> }) {
  const m = seat.get(`${ch}|${districtKey(d)}`);
  return <>{short(ch)} {districtKey(d)}{m && <> · <a {...linkProps(detailPath("legislators", m.id))}>{m.name}</a>
    {m.party && <span className="muted"> {m.party}</span>}</>}</>;
}

function GapRow({ g }: { g: Gap }) {
  return (
    <tr>
      <td>{g.label[0].toUpperCase() + g.label.slice(1)}<span className="muted"> · {F(g.count)}{g.rough ? " · rough" : ""}</span></td>
      <td className="r num">{P(g.share)}</td>
      <td className="r">{P(g.state)}</td>
    </tr>
  );
}

function DistrictMap({ file, code, ch, seat }: { file: { map: { w: number; h: number; paths: Record<string, string> } }; code: string;
                                                   ch: "House" | "Senate"; seat: Map<string, Member> }) {
  const { w, h, paths } = file.map;
  const geo = useMemo(() => {
    const out: Record<string, { box: NonNullable<ReturnType<typeof pathBox>>; c: [number, number] | null }> = {};
    for (const [d, p] of Object.entries(paths)) { const b = pathBox(p); if (b) out[d] = { box: b, c: centroid(p) }; }
    return out;
  }, [paths]);
  // the districts that border this one, listed under the map in number order (memoised: it compares outlines)
  const named = useMemo(() => bordering(paths, code, w)
    .sort((a, b) => Number(districtKey(a)) - Number(districtKey(b)) || a.localeCompare(b)), [paths, code, w]);
  const me = geo[code];
  if (!me) return null;
  const view = viewAround(me.box, w, h);
  const vw = view.x1 - view.x0, vh = view.y1 - view.y0;
  const near = Object.keys(geo).filter((d) => d !== code && overlaps(geo[d].box, view));
  const font = vw / 40;
  const lbl = (d: string, cls: string) => {
    const b = geo[d].box;
    // a number only where the district is wide enough to hold it (Richmond's small districts would pile up)
    const lp = d === code ? geo[d].c : (b.x1 - b.x0 > font * 2.2 && b.y1 - b.y0 > font * 1.6 ? labelPoint(geo[d].c, view) : null);
    return lp && <text x={lp[0]} y={lp[1]} fontSize={d === code ? font * 1.4 : font} textAnchor="middle" dominantBaseline="middle" className={cls}>{districtKey(d)}</text>;
  };
  return (
    <>
      <div className="lg-map">
        <svg viewBox={`${view.x0} ${view.y0} ${vw} ${vh}`} role="img" aria-labelledby="lg-map-t" className="lg-map-main">
          <title id="lg-map-t">{chamberLabel(ch)} district {districtKey(code)} and the districts around it</title>
          <rect x={view.x0} y={view.y0} width={vw} height={vh} className="lg-map-bg" />
          {near.map((d) => {
            const m = seat.get(`${ch}|${districtKey(d)}`);
            const shape = <path d={paths[d]} className="lg-map-nb" vectorEffect="non-scaling-stroke" />;
            return <g key={d}>{m ? <a {...linkProps(detailPath("legislators", m.id))} aria-label={`${short(ch)} ${districtKey(d)}, ${m.name}`}>{shape}</a> : shape}</g>;
          })}
          {near.map((d) => <g key={`l${d}`}>{lbl(d, "lg-map-lbl")}</g>)}
          <path d={paths[code]} className="lg-map-me" vectorEffect="non-scaling-stroke" />
          {lbl(code, "lg-map-lbl me")}
        </svg>
        <svg viewBox={`0 0 ${w} ${h}`} className="lg-map-loc" aria-hidden="true">
          {Object.entries(paths).map(([d, p]) => d === code ? null : <path key={d} d={p} className="lg-loc-d" vectorEffect="non-scaling-stroke" />)}
          <path d={paths[code]} className="lg-loc-me" />
          <rect x={view.x0} y={view.y0} width={vw} height={vh} className="lg-loc-view" vectorEffect="non-scaling-stroke" />
        </svg>
      </div>
      {named.length > 0 && (
        <p className="lg-foot lg-nb">Bordering districts: {named.map((d, i) => <span key={d}>{i ? ", " : ""}<Seat ch={ch} d={d} seat={seat} /></span>)}.
          {" "}The small map shows where it is in {STATE.name}.</p>
      )}
    </>
  );
}

/** The outcome chip's words (web/src/data/outcome_label.ts), incl. option D for carried-over bills (owner 2026-12-19). */
import { progressLabel, cardState } from "/tmp/outcome_label.mjs";
let pass=0,fail=0;
const is=(n,g,w)=>{const ok=JSON.stringify(g)===JSON.stringify(w);
  console.log(`  ${ok?"ok  ":"FAIL"} ${n} -> ${JSON.stringify(g)}${ok?"":` (want ${JSON.stringify(w)})`}`);ok?pass++:fail++;};
const B=(outcome,extra={})=>({outcome,floorHouse:"",floorSenate:"",...extra});

is("carried over AND failed reads as dead, with why", progressLabel(B("dead",{carriedFailed:true})), "Dead · carried over from last session");
is("an ordinary dead bill stays Dead", progressLabel(B("dead")), "Dead");
is("a carried bill LIS has not failed stays Carried over", progressLabel(B("carried_over")), "Carried over");
is("the flag means nothing on a live bill", progressLabel(B("in_progress",{carriedFailed:true})), "In progress");
is("floor progress still refines in-progress", progressLabel(B("in_progress",{floorHouse:"passed"})), "Passed the House");
is("California says Assembly", progressLabel(B("in_progress",{floorHouse:"passed"}), (c)=>c==="House"?"Assembly":c), "Passed the Assembly");
is("card: carried+failed -> short chip, reason in the status line", cardState(B("dead",{carriedFailed:true})), {chip:"Dead",note:"Carried over from last session"});
is("card: other states keep their full label", cardState(B("in_progress",{floorHouse:"passed"})), {chip:"Passed the House",note:""});
console.log(`\n${pass} pass, ${fail} fail`); process.exit(fail?1:0);

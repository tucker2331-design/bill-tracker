// Run after a change to how the site loads: node tools/verify_site/run.mjs --state PA --dist web/dist-pa --out <folder> --pages /search --steps tools/verify_site/steps/stuck_tab.mjs
// Read the five PASS / STUCK lines. The run itself ends "FAIL steps" with one console error, the missing file this breaks on purpose.
// A tab that wakes before the network does, or whose first reads fail, must recover by itself.
export default async ({page,base})=>{ const c=page.context();const res=[];
 const say=(n,ok,x='')=>{res.push(ok);console.log(ok?'PASS':'STUCK',n,x)};
 const text=async()=>(await page.innerText('body')).replace(/\s+/g,' ').slice(0,110);
 const run=async(name,pattern,times)=>{let n=0;await page.route(pattern,r=>{n++;return n<=times?r.abort('internetdisconnected'):r.continue()});
  await page.goto(base+'/health',{waitUntil:'domcontentloaded'}); await page.waitForTimeout(1500);
  const before=await text(); await page.evaluate(()=>window.dispatchEvent(new Event('focus'))); 
  const ok=await page.getByText('Open problems').first().waitFor({timeout:15000}).then(()=>true,()=>false);
  say(name,ok,ok?'':'| page still says: '+await text()); await page.unroute(pattern);};
 await run('sign-in check fails once on waking',/\/api\/session/,1);
 await run('team check fails once',/\/api\/team\/status/,1);
 await run('bill data fails once',/tab=Bill_Tracker$/,1);
 // the old page asks for a script file that a newer release has replaced
 let first=true; await page.route(base+'/health',async r=>{ if(!first) return r.continue(); first=false; const x=await r.fetch(); r.fulfill({response:x,body:(await x.text()).replace(/index-[\w-]+\.js/,'index-OLDOLD12.js')})});
 await page.goto(base+'/health'); const ok=await page.getByText('Open problems').first().waitFor({timeout:12000}).then(()=>true,()=>false); say('page from an older release',ok,ok?'':'| page says: "'+await text()+'"');
 let h=0; await page.unroute(base+'/health'); await page.route(/tab=Metrics_History/,r=>{h++;return h<=1?r.abort('timedout'):r.continue()});
 await page.goto(base+'/health'); await page.getByText('Open problems').first().waitFor(); await page.waitForTimeout(6000);
 const t=await page.innerText('body'); say('alert history fails once',!/Alert history/.test(t));
 if(res.includes(false)) throw new Error(res.filter(x=>!x).length+' of '+res.length+' stay stuck');};

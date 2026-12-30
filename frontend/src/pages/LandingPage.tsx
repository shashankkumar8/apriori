import React,{useState} from "react";
import {createPlan,DEFAULT_CONSTRAINTS,formatInr,formatViews} from "../lib/api";
import {handoff} from "../lib/handoff";

const briefs=[
 ["Sunscreen","Launch a sunscreen for college students. Prioritize predictable reach."],
 ["Earbuds","Introduce wireless earbuds to coding students."],
 ["Protein bar","Launch a protein bar for first-time gym members."],
];
export const LandingPage: React.FC<{onNavigate:(path:string)=>void}> = ({onNavigate})=>{
 const [brief,write]=useState(briefs[0][1]);
 const [budget,setBudget]=useState("1000000");
 const [result,show]=useState<Awaited<ReturnType<typeof createPlan>>>();
 const [busy,wait]=useState(false);
 const [error,warn]=useState("");
 const [elapsed,tick]=useState(0);
 const active=React.useRef<AbortController|null>(null);
 React.useEffect(()=>()=>active.current?.abort(),[]);
 const p=result?.plan;
 const submit=async(e:React.FormEvent)=>{
   e.preventDefault(); if(busy)return;
   if(brief.trim().length<3){warn("Describe your product and audience first.");return}
   warn("");wait(true);tick(0);
   const controller=new AbortController();
   active.current=controller;
   const start=Date.now();
   const timer=window.setInterval(()=>tick(Math.floor((Date.now()-start)/1000)),1000);
   const timeout=window.setTimeout(()=>controller.abort(),120000);
   try{
     const res=await createPlan({...DEFAULT_CONSTRAINTS,vertical:null,verticals:[],brief_text:brief.trim(),budget_inr:Number(budget)},null,controller.signal);
     if(res.plan.constraints.budget_inr!==Number(budget))warn("The brief and budget disagree. Remove the amount from the brief and set it below.");
     else if(!res.plan.allocations.length)warn(res.plan.infeasible_reason||"No eligible creators. Try a higher budget or another brief.");
     else {show(res);requestAnimationFrame(()=>document.getElementById("brief")?.scrollIntoView({block:"nearest"}))}
   }catch{
     warn(controller.signal.aborted && Date.now()-start<120000
       ? "Stopped waiting. Your brief and budget are still here."
       : "No response from the studio. Retry with the same inputs or open the portable planner below.");
   }finally{
     window.clearInterval(timer);window.clearTimeout(timeout);active.current=null;wait(false);
   }
 };
 const open=()=>{if(result){handoff.pending=result;onNavigate("/plan")}};
 return <div className="launch">
  <header><b><i aria-hidden="true">◩</i> Apriori</b><nav>
    <button onClick={()=>onNavigate("/lab")}>Evidence Lab ↗</button>
    <button onClick={()=>onNavigate("/trust")}>Trust Center</button>
    <a href="#brief">Plan a campaign ↓</a></nav></header>
  <main>
   <article>
    <small><em/> YOUTUBE CAMPAIGN PLANNER</small>
    <h1>Who gets<br/>your <i>budget?</i></h1>
    <p>Turn a campaign brief into a shortlist of creators, a post count and a price for each deal.</p>
    <div className="dial">
      <svg viewBox="0 0 118 118" aria-label="Maximum share per creator, 30 percent" role="img">
       {Array.from({length:60},(_,i)=><path key={i} transform={'rotate('+i*6+' 59 59)'} d="M59 3V16" strokeWidth="2.8" stroke={i<18?"#c0fa84":"#45665d"}/>)}
       <text x="59" y="66" textAnchor="middle" fill="white" fontSize="23">30%</text>
      </svg>
      <div><small>PER CREATOR LIMIT</small><strong>{formatInr(Math.floor(Number(budget)*0.3))}</strong><span>Spread spend across the shortlist.</span></div>
    </div>
   </article>
   <section id="brief">
    <div className="ticket"><small>{p?"02 / SHORTLIST":"01 / CAMPAIGN BRIEF"}</small><span>INR · ₹</span></div>
    {p?<div className="slate">
      <h2 role="status">{formatInr(p.allocated_inr)} allocated</h2>
      <p>{p.allocations.length} creators · {p.allocations.reduce((s,a)=>s+a.posts,0)} posts · {formatViews(p.total_views_q50)} median views</p>
      <div className="rows">{p.allocations.map(a=><div key={a.creator_alias_id}><b>{a.creator_alias_id}</b><progress value={a.total_fee_inr} max={p.constraints.budget_inr*.3}/><span>{formatInr(a.total_fee_inr)}</span></div>)}</div>
      <p>Simulated fees. Estimates use historical views measured at varying ages.</p>
      <button className="build" onClick={open}>Open plan &amp; edit quotes <span>→</span></button>
      <button onClick={()=>show(undefined)}>← Edit brief</button>
    </div>:<form onSubmit={submit}>
     <h2>Plan your spend</h2>
     <fieldset disabled={busy}>
      <label htmlFor="lp-brief">Product and audience</label>
      <textarea rows={3} id="lp-brief" maxLength={2000} required value={brief} onChange={e=>write(e.target.value)}/>
      <div className="samples">{briefs.map(([label,value])=><button key={label} type="button" aria-pressed={brief===value} onClick={()=>write(value)}>{label}</button>)}</div>
      <label htmlFor="money">Campaign budget in rupees</label>
      <div className="money">₹ <input required type="number" min="1000" max="500000000" id="money" value={budget} onChange={e=>setBudget(e.target.value)}/></div>
      <div className="samples">{[3,6,10].map(n=><button type="button" key={n} aria-pressed={Number(budget)===n*100000} onClick={()=>setBudget(String(n*100000))}>₹{n} lakh</button>)}</div>
      <button className="build" type="submit">{busy?"Checking forecasts and fees…":"Build my plan"} <span>→</span></button>
     </fieldset>
     {busy&&<div className="waiting">
       <p role="status">{elapsed<8?"Request sent. You can stop waiting without losing your inputs.":"The shared server can take about a minute on the first request. Keep this page open."}</p>
       <button type="button" onClick={()=>active.current?.abort()}>Stop waiting</button>
       <span aria-live="off">{elapsed}s</span>
     </div>}
     {error&&<p role="alert">{error}</p>}
     {(error||elapsed>=8&&busy)&&<a className="backup-link" href="https://apriori-campaign-desk.onrender.com/?portable=1" target="_blank" rel="noreferrer">Try the portable planner in a new tab</a>}
     <p>Use fictional briefs. Gemini may process your text. Starting fees are simulated. Add your own quotes in the plan.</p>
    </form>}
   </section>
  </main>
  <footer><div><small>MODEL CHECK / 01</small><h2>How reliable are the forecasts?</h2></div><div><strong>11,760</strong>held-out uploads</div><div><strong>83.7%</strong>inside the 80% interval</div><button onClick={()=>onNavigate("/lab")}>Inspect results ↗</button></footer>
  <aside>Shared demo · Plans reset on restart. <a href="https://apriori-campaign-desk.onrender.com/?portable=1">Open portable planner ↗</a></aside>
 </div>
};

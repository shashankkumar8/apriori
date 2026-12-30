import React from "react";
import type {PlanArtifact} from "../types/apriori";
import {formatViews,formatInr} from "../lib/api";

export function PlanBreakdown({plan,prior,children}:{plan:PlanArtifact;prior:PlanArtifact|null;children:React.ReactNode}){
 const [order,sort]=React.useState("spend");
 const {allocations:rows,constraints:c}=plan;
 const ranked=[...rows].sort((a,b)=>order==="spend"?b.total_fee_inr-a.total_fee_inr:b.pred_views_q50-a.pred_views_q50);
 const quoted=rows.reduce((sum,a)=>sum+(c.price_overrides_inr[a.creator_alias_id]?a.total_fee_inr:0),0);
 return <section className="allocation" aria-live="polite">
   <div className="plan-meta"><span>YouTube / Revision {plan.version}</span><span>{c.quotes_only?"Quotes only":quoted===0?"Simulated fees":"Includes entered fees"}</span></div>
   <h1>{rows.length} creators · {rows.reduce((n,a)=>n+a.posts,0)} posts</h1>
   <p>{c.brief_text}</p>
   <div className="numbers">
     <div>Planned spend<strong>{formatInr(plan.allocated_inr)}</strong>of {formatInr(c.budget_inr)}</div>
     <div>Unallocated<strong>{formatInr(c.budget_inr-plan.allocated_inr)}</strong>{formatInr(quoted)} in entered fees</div>
     <div>Median views<strong>{formatViews(plan.total_views_q50)}</strong>Range {formatViews(plan.total_views_q10)} – {formatViews(plan.total_views_q90)}</div>
   </div>
   {prior&&plan.version>prior.version&&<div className="change-note">Previous allocation {formatInr(prior.allocated_inr)} · Median views {formatViews(prior.total_views_q50)} → {formatViews(plan.total_views_q50)}</div>}
   {children}
   <div className="list-head"><h2>Creator allocation</h2>
     <label>Sort by <select value={order} onChange={e=>sort(e.target.value)}><option value="spend">Highest spend</option><option value="reach">Views per post</option></select></label>
   </div>
   <div className="line-plan labels"><span>Creator</span><span>Fee per post</span><span>Budget share</span><span>Total fees</span><span>Views / post</span><span/></div>
   {ranked.map(a=><details key={a.creator_alias_id}>
     <summary className="line-plan">
       <b>{a.creator_alias_id}<small>{a.posts} × {a.format_type}</small></b>
       <span>{formatInr(a.unit_fee_inr)}<small>{c.price_overrides_inr[a.creator_alias_id]?"Entered":"Simulated"}</small></span>
       <span className="weight"><progress max={c.budget_inr} value={a.total_fee_inr}/>{(100*a.total_fee_inr/c.budget_inr).toFixed(1)}%</span>
       <b>{formatInr(a.total_fee_inr)}<small className="mini-label">total</small></b>
       <span>{formatViews(a.pred_views_q50)}<small className="mini-label">views / post</small></span>
       <i aria-hidden="true"/>
     </summary>
     <div className="row-note"><b>Per-post range {formatViews(a.pred_views_q10)} – {formatViews(a.pred_views_q90)} views</b><p>{a.causal_rationale}</p></div>
   </details>)}
   <p className="fine">Select a creator for the forecast range and rationale. View counts were observed at varying post ages. Fees exclude taxes.</p>
 </section>
}

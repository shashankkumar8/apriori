import {useState} from "react";
import {useLab} from "./LabCharts";
import {formatViews} from "../lib/api";

// Use the public lab replay. Never imply that a sample belongs to a new brief.
export function ForecastSample({inspect}:{inspect:()=>void}){
  const {lab,failed}=useLab();
  const [index,select]=useState(0);
  const [post,pick]=useState(0);
  const sample=lab?.examples[index];
  const row=sample?.posts[post];
  if(!sample||!row)return <aside className="forecast-panel">{failed?"Sample data unavailable. You can still build a plan.":"Loading historical forecasts…"}</aside>;
  const top=Math.max(...sample.posts.map(p=>Math.max(p.high,p.actual)),1);
  const y=(v:number)=>190-172*v/top;
  const hit=row.actual>=row.low&&row.actual<=row.high;
  const count=sample.posts.length;
  const x=(i:number)=>14+i*412/Math.max(count-1,1);
  const points=sample.posts.map((p,i)=>[x(i),y(p.high)]).concat(sample.posts.map((p,i)=>[x(i),y(p.low)]).reverse());
  return <aside className="forecast-panel">
    <div className="sample-head"><span>Historical replay</span>
      <select aria-label="Example creator" value={index} onChange={e=>{select(+e.target.value);pick(0)}}>
        {lab?.examples.map((s,i)=><option key={i} value={i}>{s.creator}</option>)}
      </select>
    </div>
    <h2>Forecast vs. observed views</h2>
    <div className="chart-key"><span>80% forecast interval</span><span>Median</span><span>Observed</span></div>
    <div className="sample-plot">
      <span className="scale-end">{formatViews(top)}</span>
      <svg viewBox="0 0 440 206" role="img" aria-label={count+" historical posts, from zero to "+formatViews(top)+" views"}>
        {[18,61,104,147,190].map(n=><path key={n} stroke="#3b4457" strokeDasharray="3 5" d={"M0 "+n+"h440"}/>)}
        <polygon points={points.join(" ")} fill="#688dff" opacity=".32"/>
        <polyline fill="none" stroke="#98b6ff" strokeWidth="2.5" points={sample.posts.map((p,i)=>x(i)+","+y(p.mid)).join(" ")}/>
        <line x1={x(post)} x2={x(post)} y1="4" y2="195" stroke="#eff3ff" strokeDasharray="3 3"/>
        {sample.posts.map((p,i)=><circle key={i} cx={x(i)} cy={y(p.actual)} r={post===i?7:4.5} fill="#ffc681" stroke="#151e32" strokeWidth="2"/>)}
      </svg>
      <div>{sample.posts.map((p,i)=><button key={i} aria-pressed={post===i} aria-label={"Post "+(i+1)+", "+p.date+", "+p.actual+" observed views"} onMouseEnter={()=>pick(i)} onFocus={()=>pick(i)} onClick={()=>pick(i)}>{i+1}</button>)}</div>
    </div>
    <div className="sample-values" aria-live="polite">
      <span>{row.date} · Post {post+1}<strong>{hit?"Inside range":"Outside range"}</strong></span>
      <span>Forecast range<strong>{formatViews(row.low)} – {formatViews(row.high)}</strong></span>
      <span>Observed<strong>{formatViews(row.actual)}</strong></span>
    </div>
    <button className="sample-link" onClick={inspect}>See how the forecasts were tested ↗</button>
  </aside>
}

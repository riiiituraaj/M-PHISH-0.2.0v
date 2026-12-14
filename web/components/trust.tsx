"use client";
import {useEffect,useState} from "react";
import {readTrust,tone,Trust} from "../lib/trust";

export function TrustPanel({data}:{data:{id:string;url:string;trust?:Trust}}){
 const [now,setNow]=useState(Date.now());
 const t=readTrust(data,now);
 useEffect(()=>{
   if(!t || t.state==="stale" || t.state==="pending" || t.state==="unavailable")return;
   const timer=setTimeout(()=>setNow(Date.now()),Math.max(0,Date.parse(t.expires_at)-Date.now()+5));
   return ()=>clearTimeout(timer);
 },[t?.expires_at,t?.state]);
 if(!t)return <p>Trust Score unavailable for this report.</p>;
 const stale=t.state==="stale";
 const score=stale?null:t.score;
 return <section className={"trust-panel surface "+tone(t)} aria-label="M-PHISH Trust Score">
   {t.critical_actions.map((a,i)=><div className="action-alert" key={i}><strong>Review before continuing</strong><p>{a.explanation} {a.guidance}</p></div>)}
   <div className="score-line">
     <div className="trust-ring">
       <svg viewBox="0 0 110 110" aria-hidden="true"><circle cx="55" cy="55" r="48"/><circle cx="55" cy="55" r="48" pathLength="100" strokeDasharray="100" strokeDashoffset={100-(score??0)}/></svg>
       <strong>{score??"—"}</strong><small>/ 100</small>
     </div>
     <div><div className="eyebrow">M-PHISH Trust Score · {t.scope==="quick"?"Quick check":"Deep investigation"}</div>
       <h2>{t.classification}</h2>
       <p>{t.confidence} confidence · {t.coverage}% evidence coverage</p>
       <small>{new Date(t.observed_at).toLocaleString()} · {t.methodology}</small>
     </div>
   </div>
   {stale && t.score!==null && <p>Historical score {t.score}/100</p>}
   {!stale && !!t.principal_findings.length && <ul>{t.principal_findings.map((x,i)=><li key={i}>{x}</li>)}</ul>}
   <p>{t.recommendation}</p>
   <details><summary>How we assessed this website</summary><p>{t.rationale}</p>
    {t.findings.map(f=><details key={f.id}><summary>
     <span className="score-points">{f.points>0?"+":""}{f.points} pts</span> {f.observation}</summary>
     <p>{f.explanation}</p>
     <small>{f.source} · {f.group} · {f.confidence} support · {f.verification} · {new Date(f.observed_at).toLocaleString()}</small>
     {f.proposed_points!==f.points && <p>Excluded because of overlap or insufficient evidence.</p>}
    </details>)}
    <h3>Check availability</h3>
    {Object.entries(t.modalities).map(([k,m])=><div className="check-row" key={k}>
     <strong>{m.label}</strong><span>{stale&&m.state==="available"?"stale":m.state.replaceAll("_"," ")}</span>
     <small>{m.detail}</small></div>)}
   </details>
 </section>
}

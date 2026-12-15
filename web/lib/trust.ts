// Shared by the dashboard and the extension. Score calculation stays in the worker/API.
export type Trust = {
  contract_version:"trust-1"; methodology:string; input_type?: "website"|"email"|"sms"|"document"|"qr"|"file"|"browser_action";
  assessment_id:string; target:string;
  scope:"quick"|"deep"; state:"assessed"|"pending"|"unavailable"|"stale"|"insufficient";
  score:number|null; classification:string; confidence:string; coverage:number;
  modalities:Record<string,{label:string;state:string;detail:string}>;
  principal_findings:string[];
  critical_actions:{explanation:string; guidance:string}[];
  findings:{id:string; observation:string; explanation:string; source:string; group:string;
    modality:string; points:number; proposed_points:number;confidence:string;verification:string;observed_at:string}[];
  observed_at:string;expires_at:string;recommendation:string;rationale:string;
};

export function readTrust(data?:{id?:unknown;url?:unknown;trust?:unknown},now=Date.now()){
  const t=data?.trust as Trust|undefined;
  if (!t || t.contract_version!=="trust-1" || t.assessment_id!==data?.id ||
      t.target!==data?.url || !Number.isFinite(Date.parse(t.expires_at)) ||
      !Array.isArray(t.critical_actions) || !Array.isArray(t.principal_findings) ||
      !t.modalities || !Array.isArray(t.findings) ||
      (t.score!==null && (!Number.isInteger(t.score)||t.score<0||t.score>100)) ||
      (t.state==="assessed" && t.score===null) ||
      (t.score!==null && !["assessed","stale"].includes(t.state))) return;
  if(t.state==="stale" || (t.state!=="pending" && t.state!=="unavailable" && Date.parse(t.expires_at)<=now))
    return {...t,state:"stale" as const,classification:"Stale Assessment",
      recommendation:"Run a fresh investigation before relying on this result."};
  return t;
}
export function tone(t?:Trust){
  if(!t || t.state!=="assessed") return "neutral";
  if(t.critical_actions.length || t.classification==="Critical Risk" || t.classification==="High Risk")return "danger";
  return t.classification==="Caution Advised"?"caution":"positive";
}
export function changes(a:Trust,b?:Trust){
  if(!b || a.target!==b.target || a.methodology!==b.methodology || a.scope!==b.scope ||
     a.score===null || b.score===null || Date.parse(a.observed_at)<=Date.parse(b.observed_at))return;
  const ids=new Set(b.findings.map(f=>f.id));
  const added=a.findings.filter(f=>!ids.has(f.id)).map(f=>f.observation);
  const removed=b.findings.filter(f=>!a.findings.some(x=>x.id===f.id)).map(f=>f.observation);
  return {delta:a.score-b.score,added,removed};
}
export function privateAddressHints(raw:string){
  const hints:string[]=[];
  const path=raw.trim().replace(/^https?:\/\//i,"").replace(/^[^/?#]+/,"");
  if(/%(?:25|2f|40|5c|3a)|@|\\|\/\/[^/]/i.test(path))
    hints.push("Encoded delimiters or another address appear after the hostname. Check the destination.");
  if(path.length>180 || (path.match(/[?&]/g)||[]).length>8)
    hints.push("The link has many parameters or a long path.");
  if(/(?:redirect|continue|return_url|next)=|\/(?:verify|signin|login).*(?:account|password|token)/i.test(path))
    hints.push("This link includes a redirect or sign-in pattern. Check where it leads.");
  return hints;
}


export function messageCheck(input:string,kind:string){
 const text=input.slice(0,12000);
 const signals=[
   [/act now|immediately|urgent|suspended|within 24 hours|तुरंत|ahora/i,"Pressure to act"],
   [/verify your account|password|one.time code|\botp\b|पासवर्ड|contraseña/i,"Verification or credentials"],
   [/wire transfer|gift card|pay now|crypto|भुगतान|pague/i,"Payment request"],
   [/virus detected|security alert|device.{0,15}infected/i,"Security warning"]
 ] as const;
 const origins=new Set<string>();
 for(const raw of text.match(/https?:\/\/[^\s<>"']+/gi)||[]){
   try{
     const u=new URL(raw.replace(/[.,;!?)]+$/,""));
     if(!u.username&&!u.password&&u.hostname.includes(".")&&u.hostname.length<254)origins.add(u.origin+"/");
   }catch{}
   if(origins.size>=8)break;
 }
 return {kind,signals:signals.filter(([r])=>r.test(text)).map(([,label])=>label),origins:Array.from(origins)};
}


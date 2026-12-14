"use client";
import {useState} from "react";
import {messageCheck} from "../lib/trust";

type Detector = new (options:{formats:string[]})=>{detect:(image:ImageBitmap)=>Promise<{rawValue:string}[]>};
export function MessageCheck({choose}:{choose:(origin:string)=>void}){
 const [result,setResult]=useState<ReturnType<typeof messageCheck>>();
 const [error,setError]=useState("");
 async function decode(file?:File){
   setResult(undefined);setError("");
   if(!file)return;
   const Reader=(window as unknown as {BarcodeDetector?: Detector}).BarcodeDetector;
   if(!Reader){setError("This browser cannot decode QR images. Paste the decoded text instead.");return;}
   try{
     if(!["image/png","image/jpeg"].includes(file.type)||file.size>2000000)throw Error();
     const image=await createImageBitmap(file,{resizeWidth:1024});
     try{
       if(image.height>4096)throw Error();
       const codes=await new Reader({formats:["qr_code"]}).detect(image);
       if(!codes.length)throw Error();
       setResult(messageCheck(codes.slice(0,3).map(c=>c.rawValue).join(" "),"QR"));
     }finally{image.close();}
   }catch{setError("Couldn’t read a QR code. Use a clear PNG or JPEG under 2 MB. No image was sent.");}
 }
 return <details className="message-check"><summary>Check a message or QR image locally</summary>
 <p>Paste public text from an email, SMS or document. Remove private details first. Nothing here is uploaded.</p>
 <form onSubmit={e=>{e.preventDefault();const form=e.currentTarget;
 const text=form.querySelector("textarea")!; setResult(messageCheck(text.value,form.querySelector("select")!.value)); text.value="";setError("");}}>
 <label>Source <select><option>Email</option><option>SMS</option><option>Document excerpt</option></select></label>
 <label>Message text<textarea required maxLength={12000} autoComplete="off" spellCheck={false}/></label>
 <button className="secondary-action">Review text</button></form>
 <label>QR image on supported browsers<input type="file" accept="image/png,image/jpeg" onChange={e=>{void decode(e.target.files?.[0]);e.target.value="";}}/></label>
 <div role="status">{error}{result && <>
 <strong>{result.kind} · Local only · Unscored</strong>
 <p>{result.signals.join(" · ")||"No matching language rules. The sender and intent remain unknown."}</p>
 <p>Contact the sender independently. Select an address to review it above without opening the link.</p>
 {result.origins.map(o=><button key={o} className="secondary-action" onClick={()=>choose(o)}>{o}</button>)}
 </>}</div></details>
}

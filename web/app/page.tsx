"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  Chrome,
  LockKeyhole,
  Link2,
  Orbit,
  Fingerprint,
  Waypoints,
  ScanLine,
  MousePointer2,
  FileCheck2,
  ChevronRight,
} from "lucide-react";
import { Core } from "../components/core";
import { TrustPanel } from "../components/trust";
import { MessageCheck } from "../components/message";
import { privateAddressHints } from "../lib/trust";
import { request,Report,createInvestigation, normalizeUrl, localAddress } from "../lib/api";
import { useInvestigations } from "../lib/useInvestigations";
import { ErrorNotice, useSession } from "../components/auth";
import { Connection } from "./browser-status";

function Recent() {
  const { user } = useSession();
  const {
    reports: items,
    error,
    loading,
  } = useInvestigations(user?.id, { limit: 3 });
  return (
    <section className="recent" id="how">
      <div className="desk-log">
        <div className="section-head">
          <h2>Recent investigations</h2>
          <Link href="/investigations">View history</Link>
        </div>
        <ErrorNotice error={error} />
        {loading && !error ? <p role="status">Loading…</p> : null}
        {!loading && !error && items.length === 0 && (
          <p>No saved investigations yet. Check a website above to start.</p>
        )}
        {items?.map((item) => (
          <Link
            className="recent-row"
            key={item.id}
            href={"/investigations/" + item.id}
          >
            <strong>{item.hostname || item.url}</strong>
            <span>{item.summary || item.status}</span>
          </Link>
        ))}
      </div>
      <div className="desk-settings">
        <h2>Browser protection</h2>
        <Connection />
        <Link href="/settings">Account and privacy settings</Link>
      </div>
    </section>
  );
}

export default function Home() {
  const { user } = useSession();
  const router = useRouter();
  const [focused, setFocused] = useState(false);
  const [url, setUrl] = useState("");
  const [result, setResult] = useState<ReturnType<typeof localAddress>>();
  const [quick,setQuick]=useState<{owner:string;data:Report}>();
  const [visual,setVisual]=useState(false);
  async function quickCheck(){
    if(!result || !user || busy)return;
    setBusy(true);setError(null);setQuick(undefined);
    try{
      const data=await request<Report>("/api/v1/quick-check",{method:"POST",body:JSON.stringify({url:result.origin})});
      if(data.url!==result.origin)throw Error("This check returned a different address.");
      setQuick({owner:user.id,data});
    }catch(e){setError(e);}finally{setBusy(false);}
  }
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  let origin = "";
  try {
    origin = normalizeUrl(url);
  } catch {}
  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      const check = localAddress(url);
      check.reasons.push(...privateAddressHints(url));
      setQuick(undefined);setUrl(check.origin);
      setResult(check);
    } catch {
      setError(
        new Error(
          "Enter a website like example.com without a username or password.",
        ),
      );
    }
  }
  async function investigate() {
    if (!result || busy) return;
    setBusy(true);
    try {
      const job = await createInvestigation(result.origin,visual);
      router.push("/investigations/" + encodeURIComponent(job.id));
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }
  return (
    <main className="home">
      <section className="hero" aria-label="Website checker">
        <div className="sky" aria-hidden="true">
          <svg preserveAspectRatio="none" viewBox="0 0 1500 280">
            {Array.from({ length: 31 }, (_, i) => (
              <path
                key={i}
                d={`M-20 ${60 + i * 4} C 360 ${355 - i * 6}, 640 ${50 + i * 10}, 982 ${172 + i * 2} S 1350 ${65 + i * 7}, 1550 ${15 + i * 2}`}
                fill="none"
                stroke="currentColor"
                strokeDasharray={i % 6 === 0 ? "none" : "1 5"}
                opacity={i % 6 === 0 ? 0.13 : 0.32}
                strokeWidth=".8"
              />
            ))}
          </svg>
        </div>
        <div className="arrival">
          <div className="eyebrow">
            <span className="beacon" /> Digital trust intelligence
          </div>
          <h1>
            Know before
            <br /> you <em>trust.</em>
          </h1>
          <p className="intro">
            Understand suspicious websites and sensitive online actions before
            sharing your information.
          </p>
        </div>
        <figure className="instrument">
          <Core
            phase={
              busy ? "working" : result ? "review" : focused ? "focus" : "rest"
            }
          />
          <figcaption>
            <Orbit size={15} /> AEGIS Core <span> / </span> Illustration
          </figcaption>
        </figure>
        <section className="checker" id="check">
          <form onSubmit={submit}>
            <label className="sr-only" htmlFor="target">
              Website URL
            </label>
            <div className="entry">
              <Link2 size={23} aria-hidden="true" />
              <input
                id="target"
                value={url}
                required
                disabled={busy}
                maxLength={2048}
                inputMode="url"
                autoCapitalize="none"
                spellCheck={false}
                autoComplete="off"
                placeholder="Paste a website address"
                aria-describedby="scope"
                onFocus={() => setFocused(true)}
                onBlur={() => setFocused(false)}
                onChange={(e) => {
                  setUrl(e.target.value);
                  setResult(undefined);
                  setError(null);
                }}
              />
              <button className="primary-action" disabled={busy}>
                Check a website <ArrowRight size={18} />
              </button>
            </div>
            <p id="scope" className="privacy-line">
              <LockKeyhole size={15} />
              {origin && !result
                ? "Only this address will be checked · " + origin
                : "This first check stays in your browser."}
            </p>
          </form>
          <ErrorNotice error={error} />
          {result && (
            <section role="status" className="summary">
              <h2>
                {result.reasons.length
                  ? "Review this address"
                  : "Not enough information"}
              </h2>
              <strong>{result.origin}</strong>
              {result.reasons.map((reason) => (
                <p key={reason}>{reason}</p>
              ))}
              <p>
                Only the address was checked. We couldn’t verify who runs this
                site. Open the organization’s website independently before
                sharing details.
              </p>
              {user ? (
                <>
                  <p>
                    An investigation sends only the address above to your
                    account. It leaves out private paths and queries.
                  </p>
                  <div className="button-row">
                    <button className="secondary-action" disabled={busy} onClick={quickCheck}>Quick Trust Score check</button>
                  </div>
                  {quick?.owner===user.id && quick?.data.url===result.origin && <TrustPanel data={quick.data}/>}
                  <label className="visual-consent"><input type="checkbox" checked={visual} onChange={e=>setVisual(e.target.checked)}/> Allow an offline visual check of the public page during investigation, where available.</label>
                  <button
                    className="secondary-action"
                    disabled={busy}
                    onClick={investigate}
                  >
                    {busy ? "Submitting…" : "Start investigation"}
                  </button>
                </>
              ) : (
                <Link href="/signin">Sign in for more checks</Link>
              )}
            </section>
          )}
          <MessageCheck choose={value=>{if(!busy){setUrl(value);setQuick(undefined);setError(null);setResult(localAddress(value));document.getElementById("target")?.focus();}}}/>
          <section className="demo-callout surface" aria-label="Demo Lab">
            <div>
              <div className="eyebrow">Controlled experience</div>
              <strong>Explore the M-PHISH Demo Lab</strong>
              <p>
                {user
                  ? "Run real assessment engines on isolated website, message, QR, download and interaction examples."
                  : "Sign in to run isolated examples. Synthetic reports stay out of investigation history."}
              </p>
            </div>
            <Link href="/demo" className="secondary-action">
              Open Demo Lab <ArrowRight size={17} />
            </Link>
          </section>
          <Link href="/browser" className="more">
            <Chrome size={20} /> Get browser protection{" "}
            <ArrowUpRight size={16} />
          </Link>
        </section>
      </section>
      {user ? <Recent /> : <Guide />}
    </main>
  );
}

const phases = [
  {
    icon: Fingerprint,
    label: "Identity",
    detail:
      "Does the name on the page match the website you intended to visit?",
    note: "A familiar logo can be copied.",
  },
  {
    icon: Waypoints,
    label: "Destination",
    detail: "Where will the form send your details?",
    note: "A separate payment service may be legitimate. Check the recipient before you pay.",
  },
  {
    icon: ScanLine,
    label: "Information",
    detail: "What kinds of information does the page request?",
    note: "The extension can recognise a password field without reading your password.",
  },
  {
    icon: Orbit,
    label: "Context",
    detail: "Does this action fit what you came here to do?",
    note: "Reading a page and signing in can call for different decisions.",
  },
  {
    icon: FileCheck2,
    label: "Evidence",
    detail: "What could the investigation actually check?",
    note: "Reports separate observed facts from missing checks and predictions.",
  },
  {
    icon: MousePointer2,
    label: "Decision",
    detail: "Should you continue, pause or check another way?",
    note: "If in doubt, open the organisation’s website independently.",
  },
];
function Guide() {
  const [index, pick] = useState(0);
  const [step, show] = useState(0);
  const phase = phases[index];
  const Icon = phase.icon;
  return (
    <>
      <section className="story" id="how" aria-label="How it works">
        <div className="eyebrow">How it works</div>
        <h2>
          See where your <em>details go.</em>
        </h2>
        <div className="signals">
          {phases.map(({ icon: Symbol, label }, i) => (
            <button
              key={label}
              aria-pressed={i === index}
              onClick={() => pick(i)}
            >
              <Symbol size={23} />
              {label}
            </button>
          ))}
        </div>
        <div className="explain" aria-live="polite">
          <Icon size={32} />
          <div>
            <h3>{phase.detail}</h3>
            <p>{phase.note}</p>
          </div>
        </div>
      </section>
      <section className="story split">
        <div>
          <div className="eyebrow">Browser protection</div>
          <h2>
            A pause before you <em>share.</em>
          </h2>
          <p>
            Review a supported form or software download before you continue.
            Some ways a page sends data can go unseen.
          </p>
          {[
            "Start local protection",
            "Check the current website",
            "Review a paused action",
          ].map((label, i) => (
            <button
              className="walk"
              key={label}
              aria-pressed={step === i}
              onClick={() => show(i)}
            >
              <span>0{i + 1}</span>
              {label}
              <ChevronRight size={18} />
            </button>
          ))}
          <Link href="/browser" className="more">
            Installation and optional account access <ArrowRight size={18} />
          </Link>
        </div>
        <figure className="showcase">
          <img
            loading="lazy"
            src={["/welcome.png", "/popup.png", "/review.png"][step]}
            alt={
              [
                "Welcome screen with local protection button",
                "Popup with local address check",
                "Extension review of a controlled form",
              ][step]
            }
          />
          <figcaption>Chromium extension · Controlled example</figcaption>
        </figure>
      </section>
      <section className="story split info">
        <div>
          <div className="eyebrow">
            <LockKeyhole size={17} /> Privacy
          </div>
          <h2>You choose what leaves your device.</h2>
          <p>
            Start with a local address check. A separate account investigation
            sends the site address without its path, query or fragment.
            Extension sharing requires another choice.
          </p>
          <Link href="/privacy">Review privacy and limits</Link>
        </div>
        <div>
          <div className="eyebrow">
            <Orbit size={17} /> Research
          </div>
          <h2>Trace a finding back to its source.</h2>
          <p>
            Investigations connect observations about an address, public page
            and recipients to advice for each action. Missing evidence stays
            visible. A check can’t certify a website.
          </p>
          <Link href="/demo">Explore a sample report after signing in</Link>
        </div>
      </section>
      <section className="story closer">
        <h2>
          A more informed way to <em>navigate the internet.</em>
        </h2>
        <div className="button-row">
          <a className="primary-action" href="#target">
            Check a website <ArrowRight size={18} />
          </a>
          <Link className="secondary-action" href="/browser">
            Get browser protection
          </Link>
        </div>
      </section>
    </>
  );
}

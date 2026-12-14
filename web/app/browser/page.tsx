import Link from "next/link";
import { Connection } from "../browser-status";

export default function Browser() {
  return (
    <main className="narrow">
      <div className="eyebrow">Browser protection</div>
      <h1>Check before you share.</h1>
      <p className="intro">
        M-PHISH X can pause a sensitive form or a direct software download so
        you can review its destination.
      </p>
      <section className="surface setting-card">
        <h2>Availability</h2>
        <p>
          This development build has no public store listing. If you already
          have a test copy, choose <strong>Use local protection</strong> to
          start without an account.
        </p>
        <Connection />
        <Link href="/#check">Check an address here</Link>
      </section>
      <h2>What stays on your device</h2>
      <p>
        Local checks use website addresses and the types of information a form
        requests. They don’t read your answers. Some page scripts and embedded
        forms can send information outside these checks.
      </p>
      <h2>Optional account checks</h2>
      <p>
        In a connected build, choose Connect account, sign in and approve.
        Sharing stays off until you enable it in the extension. You can
        disconnect at any time.
      </p>
      <Link href="/privacy">Read the privacy details</Link>
    </main>
  );
}

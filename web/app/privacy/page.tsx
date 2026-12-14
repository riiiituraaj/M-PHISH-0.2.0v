import Link from "next/link";
import { Globe, HardDrive, History, Share2 } from "lucide-react";

export default function PrivacyPage() {
  return (
    <main className="narrow">
      <div className="eyebrow">Privacy and limitations</div>
      <h1>What leaves your device?</h1>
      <p className="intro">
        The first address check runs in your browser. You decide when to ask for
        a closer look.
      </p>
      <div className="observation-grid">
        <section className="surface setting-card">
          <HardDrive aria-hidden="true" />
          <h2>Local checks</h2>
          <p>
            The website can check whether you’re signed in without sending the
            address you entered. The local extension checks addresses and the
            types of details a form asks for. It doesn’t read your answers.
          </p>
        </section>
        <section className="surface setting-card">
          <Globe aria-hidden="true" />
          <h2>Investigations</h2>
          <p>
            When you start an investigation, the dashboard sends the website
            address without the page path, query or fragment. For example,{" "}
            <strong>shop.example/orders</strong> becomes{" "}
            <strong>shop.example</strong>. The site name itself can reveal
            sensitive information.
          </p>
          <p>
            The service may inspect the public page. A report can include page
            titles and information about where forms send data.
          </p>
        </section>
        <section className="surface setting-card">
          <Share2 aria-hidden="true" />
          <h2>Optional sharing</h2>
          <p>
            Connecting an account leaves sharing off. If you enable online
            checks, the extension can send site names, form destinations, field
            types and counts. Deeper checks can create investigations
            automatically.
          </p>
          <p>
            When you and the operator enable an AI service, it can receive
            selected evidence details. It cannot change the assessment.
          </p>
        </section>
        <section className="surface setting-card">
          <History aria-hidden="true" />
          <h2>History and deletion</h2>
          <p>
            The service stores your account email, a password hash, session
            records and settings. Choose 1 to 30 days of history or switch it
            off. With history off, new results remain available for up to an
            hour.
          </p>
          <p>
            You can delete reports or your account. Downloaded files stay on
            your device. Backups follow the operator’s retention policy.
          </p>
        </section>
      </div>
      <section className="surface setting-card">
        <h2>What a check can miss</h2>
        <p>
          A public page may differ from what you see after signing in. Some
          embedded forms and scripts can send data outside these checks. A
          result can’t certify a website, identify its owner or guarantee a file
          is safe.
        </p>
        <Link className="text-button" href="/settings">
          Manage privacy settings
        </Link>
      </section>
    </main>
  );
}

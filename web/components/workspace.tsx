"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect } from "react";
import { SessionControl, useSession } from "./auth";

export function Workspace({ children }: { children: React.ReactNode }) {
  const { user } = useSession();
  const path = usePathname();
  useEffect(() => {
    function reflect(event: PointerEvent) {
      if (event.pointerType !== "mouse" || !(event.target instanceof Element))
        return;
      const el = event.target.closest<HTMLElement>(
        "button,.primary-action,.secondary-action,.entry,.mast .wrap",
      );
      if (!el) return;
      const r = el.getBoundingClientRect();
      el.style.setProperty(
        "--light",
        Math.round((100 * (event.clientX - r.left)) / r.width) + "%",
      );
    }
    document.addEventListener("pointermove", reflect, { passive: true });
    return () => document.removeEventListener("pointermove", reflect);
  }, []);
  const approval = path === "/connect";
  return (
    <>
      <a className="skip-link" href="#main-content" tabIndex={0}>
        Skip to content
      </a>
      <header className="mast">
        <div className="wrap">
          <Link className="brand" href="/" aria-label="M-PHISH X">
            <svg
              width="36"
              height="36"
              viewBox="0 0 36 36"
              fill="none"
              aria-hidden="true"
            >
              <path
                d="M2 23L18 32L34 23"
                stroke="#918cff"
                strokeWidth="3.4"
                strokeLinejoin="round"
              />
              <path
                d="M2 16.5L18 25.5L34 16.5"
                stroke="#76c4ff"
                strokeWidth="3.4"
                strokeLinejoin="round"
              />
              <path d="M1 10L18 1L35 10L18 19Z" fill="#aaf3ff" />
              <path d="M18 1V19L35 10Z" fill="#62baff" />
            </svg>
            M-PHISH <b>X</b>
          </Link>
          {!approval && (
            <>
              <nav aria-label="Primary navigation">
                <Link href="/" aria-current={path === "/" ? "page" : undefined}>
                  Overview
                </Link>
                {user ? (
                  <Link href="/investigations">Investigations</Link>
                ) : (
                  <Link href="/#how">How it works</Link>
                )}
                <Link
                  href="/browser"
                  aria-current={path === "/browser" ? "page" : undefined}
                >
                  Browser protection
                </Link>
                <Link href="/privacy">Privacy</Link>
              </nav>
              <SessionControl />
            </>
          )}
        </div>
      </header>
      <div id="main-content" tabIndex={-1}>
        {children}
      </div>
      {!approval && (
        <footer className="wrap site-footer">
          <span className="wordmark">M-PHISH X</span>
          <Link href="/privacy">Privacy and limitations</Link>
          {user && (
            <>
              <Link href="/investigations">History</Link>
              <Link href="/settings">Settings</Link>
            </>
          )}
          <Link href="/research">Research</Link>
          <Link href="/demo">Demo</Link>
          {user?.role === "admin" && <Link href="/admin">Operations</Link>}
        </footer>
      )}
    </>
  );
}

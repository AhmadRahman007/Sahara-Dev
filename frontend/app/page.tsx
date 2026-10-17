// FILE: frontend/app/page.tsx | LANDING / HOME PAGE (splash, hero, services)
"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import styles from "./home.module.css";


// The scales of justice as three separate pieces: left pan, right pan, and the body.
// The pans arrive from above, the body arrives from below, and they meet in the centre.
function ScalesPart({ part, className, delay }: { part: "panL" | "panR" | "body"; className: string; delay: string }) {
  return (
    <svg className={className} style={{ animationDelay: delay }} viewBox="0 0 200 200" aria-hidden="true">
      <g fill="#B8924A" stroke="#B8924A" strokeWidth="3" strokeLinecap="square">
        {part === "panL" && (
          <>
            <path d="M38 52 L22 100 M38 52 L54 100" fill="none" strokeWidth="2" />
            <path d="M20 100 H56 A18 18 0 0 1 20 100 Z" stroke="none" />
          </>
        )}
        {part === "panR" && (
          <>
            <path d="M162 52 L146 100 M162 52 L178 100" fill="none" strokeWidth="2" />
            <path d="M144 100 H180 A18 18 0 0 1 144 100 Z" stroke="none" />
          </>
        )}
        {part === "body" && (
          <>
            <path d="M100 14 L106 24 L100 34 L94 24 Z" stroke="none" />
            <path d="M100 34 V160" fill="none" />
            <path d="M38 52 Q100 40 162 52" fill="none" />
            <path d="M70 160 H130 M60 170 H140" fill="none" strokeWidth="4" />
          </>
        )}
      </g>
    </svg>
  );
}

const SEEN_KEY = "sahara_intro_seen";

const services = [
  { name: "Wealth statement", text: "John Days balances your assets and liabilities and checks them against your income.", href: "/dashboard/upload" },
  { name: "Document review", text: "Upload salary slips and tax papers. Every field is read and checked by you before it is saved.", href: "/dashboard/documents" },
  { name: "Gap detection", text: "Missing details are identified and requested from you, then added to the right fields.", href: "/dashboard/upload" },
  { name: "Tax filing", text: "The filing agent prepares your return from your verified information.", href: "/dashboard/chat" },
  { name: "Tax questions", text: "Ask anything about rates, withholding, deductions or your own return and get an answer with its legal source.", href: "/dashboard/chat" },
];

export default function Home() {
  // "checking" renders the splash on the server and first paint so returning visitors never see a flash.
  const [intro, setIntro] = useState<"checking" | "playing" | "done">("checking");

  useEffect(() => {
    let seen = false;
    try { seen = sessionStorage.getItem(SEEN_KEY) === "1"; } catch {}
    if (seen) { setIntro("done"); return; }
    setIntro("playing");
    const t = setTimeout(() => {
      try { sessionStorage.getItem(SEEN_KEY, "1"); } catch {}
      setIntro("done");
    }, 6600);
    return () => clearTimeout(t);
  }, []);

  return (
    <div className={styles.root}>
      {intro !== "done" && (
        <div className={styles.splash} aria-label="Loading Sahara" role="status">
          {intro === "playing" &&(<>
          <div className={styles.scalesWrap}>
            <ScalesPart part="panL" className={`${styles.part} ${styles.fromAbove}`} delay="0.3s" />
            <ScalesPart part="panR" className={`${styles.part} ${styles.fromAbove}`} delay="0.6s" />
            <ScalesPart part="body" className={`${styles.part} ${styles.fromBelow}`} delay="0.3s" />
          </div>
          <h1 className={styles.splashWord} aria-hidden="true">
            {"SAHARA".split("").map((c, i) => (
              <span key={i} className={i < 2 ? styles.gold : undefined} style={{ animationDelay: `${2.5 + i * 0.2}s` }}>{c}</span>
            ))}
          </h1></>)}
        </div>
      )}

      <header className={styles.nav}>
        <Link href="/" className={styles.brand}>
          <img src="/sahara-mark.svg" alt="" width={36} height={36} />
          <span>SAHARA</span>
        </Link>
        <nav className={styles.navActions} aria-label="Account">
          <Link href="/auth/login" className={styles.btnGhost}>Log in</Link>
          <Link href="/auth/signup" className={styles.btnSolid}>Sign up</Link>
        </nav>
      </header>

      <main>
        <section className={styles.hero}>
          <div className={styles.heroText}>
            <h2>Pakistani tax returns, balanced and filed.</h2>
            <p>
              Two agents work through your return with you. John Days reads your documents and
              balances your wealth statement. The filing agent prepares your return and answers
              your questions as you go.
            </p>
            <div className={styles.heroCtas}>
              <Link href="/auth/signup" className={styles.btnSolid}>Start your return</Link>
              <Link href="/auth/login" className={styles.btnGhost}>I have an account</Link>
            </div>
          </div>

          <div className={styles.agents}>
            <Link href="/dashboard/upload" className={styles.agent}>
              <span className={styles.agentRole}>Wealth statement agent</span>
              <strong>John Days</strong>
              <span>Balances your wealth statement, finds gaps across your documents, and asks you for what is missing.</span>
            </Link>
            <Link href="/dashboard/chat" className={styles.agent}>
              <span className={styles.agentRole}>Tax filing agent</span>
              <strong>Filing assistant</strong>
              <span>Files your return from your verified details and answers every tax question with the law behind it.</span>
            </Link>
          </div>
        </section>

        <section className={styles.services} aria-labelledby="svc">
          <h2 id="svc">Everything in one place</h2>
          <ul className={styles.svcList}>
            {services.map((s) => (
              <li key={s.name}>
                <Link href={s.href} className={styles.svcRow}>
                  <span className={styles.svcName}>{s.name}</span>
                  <span className={styles.svcText}>{s.text}</span>
                  <span className={styles.svcGo}>Open</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      </main>

      <footer className={styles.footer}>
        <span>Sahara. Your documents are processed on your device.</span>
        <Link href="/privacy">Privacy Policy</Link>
      </footer>
    </div>
  );
}
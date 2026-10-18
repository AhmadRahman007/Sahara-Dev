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
  { name: "Tax filing", text: "Answer a few yes or no questions, fill in your figures on an interactive board, and see whether you get a refund or owe tax for tax year 2026. Filing is currently for salaried taxpayers.", href: "/dashboard/chat" },
  { name: "Wealth statement", text: "Read your bank, JazzCash and Easypaisa statements in your browser, find unexplained money movements, and balance your Section 116 wealth statement.", href: "/dashboard/wealth" },
  { name: "Tax law questions", text: "Ask about the Income Tax Ordinance in English or Roman Urdu and get a plain answer with the exact section quoted.", href: "/dashboard/vakil" },
  { name: "Tax calculation", text: "Your tax is worked out by a fixed calculation engine, with slabs, credits and tax already deducted, so the numbers are exact.", href: "/dashboard/chat" },
  { name: "IRIS filing draft", text: "A screen by screen guide with the numbers to enter in the FBR IRIS portal, plus the records you need to keep for six years.", href: "/dashboard/chat" },
];

export default function Home() {
  // "checking" renders the splash on the server and first paint so returning visitors never see a flash.
  const [intro, setIntro] = useState<"checking" | "playing" | "done">("checking");

  useEffect(() => {
    let seen = false;
    try { seen = localStorage.getItem(SEEN_KEY) === "1"; } catch {}
    if (seen) { setIntro("done"); return; }
    setIntro("playing");
    const t = setTimeout(() => {
      try { localStorage.setItem(SEEN_KEY, "1"); } catch {}
      setIntro("done");
    }, 5500);
    return () => clearTimeout(t);
  }, []);

  return (
    <div className={styles.root}>
      {intro !== "done" && (
        <div className={styles.splash} aria-label="Loading Sahara" role="status">
          {intro === "playing" && (<>
          <div className={styles.scalesWrap}>
            <ScalesPart part="panL" className={`${styles.part} ${styles.fromAbove}`} delay="0.3s" />
            <ScalesPart part="panR" className={`${styles.part} ${styles.fromAbove}`} delay="0.6s" />
            <ScalesPart part="body" className={`${styles.part} ${styles.fromBelow}`} delay="0.3s" />
          </div>
          <h1 className={styles.splashWord} aria-hidden="true">
            {"SAHARA".split("").map((c, i) => (
              <span key={i} className={i < 2 ? styles.gold : undefined} style={{ animationDelay: `${2.5 + i * 0.2}s` }}>{c}</span>
            ))}
          </h1>
          </>)}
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
  <div className={styles.heroGradient} aria-hidden="true" />

  <div className={styles.heroInner}>
    <div className={styles.heroText}>
      <p className={styles.heroEyebrow}>Tax year 2026 · Salaried filers</p>
      <h2>Your tax return, prepared and checked.</h2>
      <p>
        Three assistants work with you. Sahara guides your filing and calculates your tax.
        Nisaab balances your wealth statement. Vakil answers your questions about the law.
        Sahara prepares your return and an IRIS filing draft — your documents stay on your device.
      </p>
      <div className={styles.heroCtas}>
        <Link href="/auth/signup" className={styles.btnSolid}>
          Start your return
        </Link>
        <Link href="/auth/login" className={styles.btnGhost}>
          I have an account
        </Link>
      </div>
      <p className={styles.heroNote}>
        No one-click filing to FBR. You get an exact IRIS draft to enter yourself.
      </p>
    </div>

    <div className={styles.agents}>
      <Link href="/dashboard/chat" className={styles.agent}>
        <span className={styles.agentRole}>Filing assistant</span>
        <strong>Sahara</strong>
        <span>
          Asks a few questions, opens a tax board for your numbers, checks them for errors,
          and calculates your refund or tax payable.
        </span>
      </Link>
      <Link href="/dashboard/wealth" className={styles.agent}>
        <span className={styles.agentRole}>Wealth statement advisor</span>
        <strong>Nisaab</strong>
        <span>
          Reads your bank and wallet statements, highlights gaps, and explains how to balance
          your wealth statement.
        </span>
      </Link>
      <Link href="/dashboard/vakil" className={styles.agent}>
        <span className={styles.agentRole}>Tax law assistant</span>
        <strong>Vakil</strong>
        <span>
          Answers questions about Pakistani income tax law in English or Roman Urdu, quoting
          the section behind each answer.
        </span>
      </Link>
    </div>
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
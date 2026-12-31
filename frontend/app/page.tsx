// FILE: frontend/app/page.tsx | LANDING PAGE (one-time intro, hero, assistants, services)
"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Guilloche, Magnetic, Monogram } from "@/components/ui";
import styles from "./home.module.css";

// The scales of justice as three separate pieces: left pan, right pan, and the body.
// The pans arrive from above, the body arrives from below, and they meet in the centre.
function ScalesPart({ part, className, delay }: { part: "panL" | "panR" | "body"; className: string; delay: string }) {
  return (
    <svg className={className} style={{ animationDelay: delay }} viewBox="0 0 200 200" aria-hidden="true">
      <g fill="currentColor" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
        {part === "panL" && (
          <>
            <path d="M38 52 L22 100 M38 52 L54 100" fill="none" strokeWidth="1.6" />
            <path d="M20 100 H56 A18 18 0 0 1 20 100 Z" stroke="none" />
          </>
        )}
        {part === "panR" && (
          <>
            <path d="M162 52 L146 100 M162 52 L178 100" fill="none" strokeWidth="1.6" />
            <path d="M144 100 H180 A18 18 0 0 1 144 100 Z" stroke="none" />
          </>
        )}
        {part === "body" && (
          <>
            <path d="M100 14 L106 24 L100 34 L94 24 Z" stroke="none" />
            <path d="M100 34 V160" fill="none" />
            <path d="M38 52 Q100 40 162 52" fill="none" />
            <path d="M70 160 H130 M60 170 H140" fill="none" strokeWidth="3.5" />
          </>
        )}
      </g>
    </svg>
  );
}

const SEEN_KEY = "sahara_intro_seen";

// Has this browser seen the intro? "checking" on the server and the first paint, so returning visitors never see a flash.
const noSubscribe = () => () => {};
function seenSnapshot(): "seen" | "new" {
  try { return localStorage.getItem(SEEN_KEY) === "1" ? "seen" : "new"; } catch { return "seen"; }
}

const services = [
  { name: "Tax filing", text: "Answer a few yes or no questions, fill in your figures on an interactive board, and see whether you get a refund or owe tax for tax year 2026. Filing is currently for salaried taxpayers.", href: "/dashboard/chat" },
  { name: "Wealth statement", text: "Read your bank, JazzCash and Easypaisa statements in your browser, find unexplained money movements, and balance your Section 116 wealth statement.", href: "/dashboard/wealth" },
  { name: "Tax law questions", text: "Ask about the Income Tax Ordinance in English or Roman Urdu and get a plain answer with the exact section quoted.", href: "/dashboard/vakil" },
  { name: "Savings and investment", text: "National Savings, bank deposits, mutual funds and pension funds compared from published rates, with the tax on each.", href: "/dashboard/amanat" },
  { name: "Tax calculation", text: "Your tax is worked out by a fixed calculation engine, with slabs, credits and tax already deducted, so the numbers are exact.", href: "/dashboard/chat" },
  { name: "IRIS filing draft", text: "A screen by screen guide with the numbers to enter in the FBR IRIS portal, plus the records you need to keep for six years.", href: "/dashboard/chat" },
];

const agents = [
  { href: "/dashboard/chat", letter: "S", name: "Sahara", ur: "سہارا", role: "Filing assistant", text: "Asks a few questions, opens a tax board for your numbers, checks them for errors, and calculates your refund or tax payable." },
  { href: "/dashboard/wealth", letter: "N", name: "Nisaab", ur: "نصاب", role: "Wealth statement advisor", text: "Reads your bank and wallet statements, highlights gaps, and explains how to balance your wealth statement." },
  { href: "/dashboard/vakil", letter: "V", name: "Vakil", ur: "وکیل", role: "Tax law assistant", text: "Answers questions about Pakistani income tax law in English or Roman Urdu, quoting the section behind each answer." },
  { href: "/dashboard/amanat", letter: "A", name: "Amanat", ur: "امانت", role: "Savings guide", text: "Compares where to keep your money from published rates, with the tax on each, and makes a plan from what you can save." },
];

const steps = [
  ["Questions", "A few yes or no questions decide what your return needs."],
  ["Your board", "Your documents and figures, section by section. SAHARA reads the documents it can."],
  ["Confirm", "A plain summary of what you entered. Your tax is worked out only from this."],
  ["Your return", "The tax, the wealth reconciliation and a screen-by-screen IRIS draft."],
];

export default function Home() {
  const seen = useSyncExternalStore(noSubscribe, seenSnapshot, () => "checking" as const);
  const [played, setPlayed] = useState(false);
  const intro = seen === "checking" ? "checking" : seen === "seen" || played ? "done" : "playing";

  function finishIntro() {
    try { localStorage.setItem(SEEN_KEY, "1"); } catch {}
    setPlayed(true);
  }
  useEffect(() => {
    if (seen !== "new") return;
    const quick = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const t = setTimeout(finishIntro, quick ? 900 : 5500);
    return () => clearTimeout(t);
  }, [seen]);

  return (
    <div className={styles.root}>
      {intro !== "done" && (
        <div className={styles.splash} aria-label="Loading Sahara" role="status">
          {intro === "playing" && (<>
            <Guilloche className={styles.splashGuil} rings={2} color="rgba(30,77,58,.22)" />
            <div className={styles.scalesWrap}>
              <ScalesPart part="panL" className={`${styles.part} ${styles.fromAbove}`} delay="0.3s" />
              <ScalesPart part="panR" className={`${styles.part} ${styles.fromAbove}`} delay="0.6s" />
              <ScalesPart part="body" className={`${styles.part} ${styles.fromBelow}`} delay="0.3s" />
            </div>
            <h1 className={styles.splashWord} aria-hidden="true">
              {"SAHARA".split("").map((c, i) => (
                <span key={i} style={{ animationDelay: `${2.5 + i * 0.2}s` }}>{c}</span>
              ))}
            </h1>
            <button type="button" className={styles.skip} onClick={finishIntro}>Skip</button>
          </>)}
        </div>
      )}

      <header className={styles.nav}>
        <Link href="/" className={styles.brand} aria-label="SAHARA home"><span className={styles.mark} aria-hidden>S</span>SAHARA</Link>
        <nav className={styles.navActions} aria-label="Account">
          <Link href="/auth/login" className={styles.btnGhost}>Log in</Link>
          <Magnetic><Link href="/auth/signup" className={styles.btnSolid}>Sign up</Link></Magnetic>
        </nav>
      </header>

      <main>
        <section className={styles.hero}>
          <Guilloche className={styles.heroGuil} rings={3} color="rgba(30,77,58,.18)" />
          <div className={styles.heroText}>
            <p className={styles.heroEyebrow}>Tax year 2026 · Salaried filers</p>
            <h2>Your tax return, <em>prepared and checked.</em></h2>
            <p className={styles.heroLede}>
              Four assistants work with you. Sahara guides your filing and calculates your tax.
              Nisaab balances your wealth statement. Vakil answers your questions about the law.
              Amanat shows where to keep your savings.
            </p>
            <div className={styles.heroCtas}>
              <Magnetic><Link href="/auth/signup" className={`${styles.btnSolid} ${styles.btnLg}`}>Start your return <ArrowRight size={17} aria-hidden /></Link></Magnetic>
              <Link href="/auth/login" className={`${styles.btnGhost} ${styles.btnLg}`}>I have an account</Link>
            </div>
            <p className={styles.heroNote}>No one-click filing to FBR. You get an exact IRIS draft to enter yourself.</p>
          </div>

          <ol className={styles.outline} aria-label="How filing works">
            {steps.map(([t, d], i) => (
              <li key={t} style={{ animationDelay: `${300 + i * 90}ms` }}>
                <span className={styles.outlineNo}>{String(i + 1).padStart(2, "0")}</span>
                <span className={styles.outlineBody}><strong>{t}</strong><span>{d}</span></span>
              </li>
            ))}
          </ol>
        </section>

        <section className={styles.agentsSection} aria-labelledby="agents-h">
          <div className={styles.sectionHead}><h2 id="agents-h">Your assistants</h2></div>
          <ul className={styles.agents}>
            {agents.map((a) => (
              <li key={a.href}>
                <Link href={a.href} className={styles.agent}>
                  <span className={styles.agentTop}><Monogram letter={a.letter} large /><span className="ur" lang="ur">{a.ur}</span></span>
                  <strong>{a.name}</strong>
                  <span className={styles.agentRole}>{a.role}</span>
                  <span className={styles.agentText}>{a.text}</span>
                  <span className={styles.agentGo}>Open {a.name}<ArrowRight size={15} aria-hidden /></span>
                </Link>
              </li>
            ))}
          </ul>
        </section>

        <section className={styles.services} aria-labelledby="svc">
          <div className={styles.sectionHead}><h2 id="svc">Everything in one place</h2></div>
          <ul className={styles.svcList}>
            {services.map((s) => (
              <li key={s.name}>
                <Link href={s.href} className={styles.svcRow}>
                  <span className={styles.svcName}>{s.name}</span>
                  <span className={styles.svcText}>{s.text}</span>
                  <span className={styles.svcGo}>Open<ArrowRight size={15} aria-hidden /></span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      </main>

      <footer className={styles.footer}>
        <span>SAHARA. Documents are read once by SAHARA&apos;s own reader and never stored.</span>
        <Link href="/privacy">Privacy Policy</Link>
      </footer>
    </div>
  );
}

"use client";

import Link from "next/link";
import styles from "./home.module.css";

export default function HomePage() {
  return (
    <div className={styles.page}>
      <div className={styles.container}>
        <h1 className={styles.title}>Welcome to SAHARA</h1>
        <p className={styles.subtitle}>
          Your AI-powered tax consultant and advisor.
        </p>
        <div className={styles.buttons}>
          <Link href="/auth/login" className={styles.loginBtn}>
            Login
          </Link>
          <Link href="/auth/signup" className={styles.signupBtn}>
            Sign Up
          </Link>
        </div>
      </div>
    </div>
  );
}
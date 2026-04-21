"use client"

import Link from "next/link"

export default function HomePage() {
  return (
    <main className="flex flex-col items-center justify-center min-h-screen bg-gray-50">
      <h1 className="text-3xl font-bold mb-4">Welcome to SAHARA</h1>
      <p className="mb-6 text-gray-700 text-center max-w-md">
        Your AI‑powered tax consultant and advisor.
      </p>
      <div className="flex gap-4">
        <Link
          href="/auth/login"
          className="bg-green-600 text-white px-4 py-2 rounded hover:bg-green-700"
        >
          Login
        </Link>
        <Link
          href="/auth/signup"
          className="border border-green-600 text-green-700 px-4 py-2 rounded hover:bg-green-600 hover:text-white"
        >
          Sign Up
        </Link>
      </div>
    </main>
  )
}

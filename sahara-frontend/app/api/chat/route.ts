// Forwards a question from the browser to the SAHARA agent server and returns
// its answer. The agent server's address comes from AGENT_API_URL in
// .env.local (default http://127.0.0.1:8000), so it is never hard-coded.
// Request bodies are never logged: they contain the user's figures.

import { NextRequest, NextResponse } from "next/server";
import { MAX_QUESTION_CHARS, type ChatRequest, type ChatResponse } from "@/lib/agent/types";

const AGENT_API_URL = (process.env.AGENT_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
// Local models can be slow, especially on the first question after starting.
const TIMEOUT_MS = 5 * 60 * 1000;

function fail(status: number, error: string) {
  return NextResponse.json({ error }, { status });
}

export async function POST(req: NextRequest) {
  let body: ChatRequest;
  try {
    body = await req.json();
  } catch {
    return fail(400, "The request couldn't be read.");
  }

  const question = typeof body.question === "string" ? body.question.trim() : "";
  if (!question) return fail(400, "Please type a question.");
  if (question.length > MAX_QUESTION_CHARS) {
    return fail(400, `Please keep your question under ${MAX_QUESTION_CHARS} characters.`);
  }

  const payload: ChatRequest = {
    question,
    profile: body.profile ?? { filer_types: ["salaried"] },
    salary_context: body.salary_context ?? null,
    business_income_annual: body.business_income_annual ?? 0,
    other_income_annual: body.other_income_annual ?? 0,
    history: Array.isArray(body.history) ? body.history.slice(-20) : [],
  };

  let res: Response;
  try {
    res = await fetch(`${AGENT_API_URL}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch (err) {
    const timedOut = err instanceof Error && (err.name === "TimeoutError" || err.name === "AbortError");
    console.error("Agent server unreachable:", timedOut ? "timeout" : err);
    return fail(
      timedOut ? 504 : 502,
      timedOut
        ? "SAHARA took too long to answer. Please try again, or ask a shorter question."
        : "SAHARA's tax engine isn't running. Start the agent server and try again."
    );
  }

  if (res.ok) {
    const data = (await res.json()) as ChatResponse;
    return NextResponse.json({
      answer: data.answer ?? "",
      citations: data.citations ?? [],
      calculations: data.calculations ?? [],
      warnings: data.warnings ?? [],
      agent_used: data.agent_used ?? "",
    } satisfies ChatResponse);
  }

  // FastAPI errors come back as { detail: string } or { detail: [{ msg, loc }] }.
  let detail = "";
  try {
    const err = await res.json();
    detail = Array.isArray(err.detail)
      ? err.detail.map((d: { msg?: string }) => d.msg).filter(Boolean).join("; ")
      : String(err.detail ?? "");
  } catch {
    /* no JSON body */
  }
  console.error("Agent server error:", res.status, detail);

  if (res.status === 422) {
    return fail(400, "SAHARA couldn't accept that question. Try rephrasing it." + (detail ? ` (${detail})` : ""));
  }
  if (res.status === 503) {
    return fail(503, "SAHARA's tax engine is busy or its model isn't available. Please try again in a moment.");
  }
  return fail(502, "Something went wrong while preparing your answer. Please try again.");
}

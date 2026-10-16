// Forwards every chat message (and the submitted board) from the browser to the SAHARA backend's
// single endpoint, POST /message, and returns its reply. The backend's address comes from
// BACKEND_API_URL in .env.local (default http://127.0.0.1:8000), so it is never hard-coded.
// Request bodies are never logged: they contain the user's answers and figures.

import { NextRequest, NextResponse } from "next/server";
import { MAX_MESSAGE_CHARS, type MessageRequest, type MessageResponse } from "@/lib/agent/types";

const BACKEND_API_URL = (process.env.BACKEND_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
const TIMEOUT_MS = 2 * 60 * 1000;

function fail(status: number, error: string) {
  return NextResponse.json({ error }, { status });
}

export async function POST(req: NextRequest) {
  let body: MessageRequest;
  try {
    body = await req.json();
  } catch {
    return fail(400, "The request couldn't be read.");
  }

  const kind =
    body.kind === "form" ? "form" : body.kind === "wealth" ? "wealth" : body.kind === "vakil" ? "vakil" : "chat";
  const text = typeof body.text === "string" ? body.text.trim() : "";
  if (text.length > MAX_MESSAGE_CHARS) {
    return fail(400, `Please keep your message under ${MAX_MESSAGE_CHARS} characters.`);
  }

  const payload: MessageRequest = {
    kind,
    text,
    form: kind === "form" ? body.form ?? {} : undefined,
    wealth: kind === "wealth" ? body.wealth ?? {} : undefined,
    state: body.state && typeof body.state === "object" ? body.state : {},
  };

  let res: Response;
  try {
    res = await fetch(`${BACKEND_API_URL}/message`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch (err) {
    const timedOut = err instanceof Error && (err.name === "TimeoutError" || err.name === "AbortError");
    console.error("Backend unreachable:", timedOut ? "timeout" : err);
    return fail(
      timedOut ? 504 : 502,
      timedOut
        ? "SAHARA took too long to reply. Please try again."
        : "SAHARA's backend isn't running. Start it and try again."
    );
  }

  if (res.ok) {
    return NextResponse.json((await res.json()) as MessageResponse);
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
  console.error("Backend error:", res.status, detail);

  if (res.status === 422) {
    return fail(400, "SAHARA couldn't accept that message." + (detail ? ` (${detail})` : ""));
  }
  return fail(502, "Something went wrong while preparing the reply. Please try again.");
}

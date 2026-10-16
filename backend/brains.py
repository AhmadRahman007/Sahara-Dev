"""
The father agent's "brain": what it uses to understand a message.

A brain does two things and nothing else:
  route(text, ctx)          -> Turn: is this an answer (to which questions, yes or no), a tax-law
                               question, or small talk?
  answer_law(q, citations, agent)  -> a short answer written ONLY from the law sections DRAG found, for the
                               taxpayer of the law agent that searched (orchestrator.py); None = just show them

It never calculates and never picks a tax rule: numbers come from tax-Calculations only.

What make_brain() builds (SaharaBrain):
  routing        router.py: keyword rules today, SAHARA's trained classifier later. Never an LLM.
  law answers    GeminiBrain (GEMINI_API_KEY in backend/.env), else ClaudeBrain (ANTHROPIC_API_KEY), else none:
                 the answer model only writes from the law sections DRAG found; with no key the sections are shown.
  John Days      the same answer model explains his wealth-statement check.
ClaudeBrain / GeminiBrain can still route by themselves (used directly in tests), with RuleBrain as the fallback.

Privacy: before any text goes to an AI API, `redact()` removes CNIC, NTN, phone, e-mail, IBAN and long
account numbers. Only the user's chat message (or a law question) is sent; never documents or the form.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Literal, Optional, Protocol

log = logging.getLogger("sahara.brain")


@dataclass
class Context:
    phase: str                               # "questions" | "board" | "calculated"
    pending: Optional[dict]                  # the question on screen: {"id", "text"}
    open_questions: dict[str, str]           # every unanswered question, in order


@dataclass
class Turn:
    kind: Literal["answer", "law", "chat", "unclear"]
    answers: dict[str, bool] = field(default_factory=dict)   # question id -> yes / no
    law_question: Optional[str] = None                       # kind = "law": what to search for
    reply: Optional[str] = None                              # kind = "chat": what to say


class Brain(Protocol):
    name: str

    def route(self, text: str, ctx: Context) -> Turn: ...

    def answer_law(self, question: str, citations: list[dict], agent: Optional[str] = None) -> Optional[str]: ...

    def advise(self, question: str, facts: dict) -> Optional[str]: ...


# ----------------------------------------------------------------------------------------------
# Privacy
# ----------------------------------------------------------------------------------------------
_REDACTIONS = [
    (re.compile(r"\bPK\d{2}\s?[A-Z]{4}(?:\s?\d){16}\b", re.I), "[IBAN]"),
    (re.compile(r"\b\d{5}-?\d{7}-?\d\b"), "[CNIC]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
    (re.compile(r"(?:\+92|0092|\b0)3\d{2}[\s-]?\d{7}\b"), "[PHONE]"),
    (re.compile(r"\bNTN\W{0,5}[A-Z]?\d{6,7}-?\d\b", re.I), "NTN [NTN]"),
    (re.compile(r"\b\d{10,}\b"), "[NUMBER]"),
]


def redact(text: str) -> str:
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


# ----------------------------------------------------------------------------------------------
# Rules (no AI)
# ----------------------------------------------------------------------------------------------
YES = {"yes", "y", "yeah", "yep", "yup", "sure", "haan", "han", "ha", "ji", "jee", "jii", "correct", "right",
       "true", "affirmative", "ok", "okay"}
NO = {"no", "n", "nope", "nah", "nahi", "nahin", "na", "never", "none", "false", "not"}
QUESTION_WORDS = {"what", "how", "why", "when", "which", "who", "where", "can", "could", "should", "would",
                  "is", "are", "does", "do", "will", "kya", "kaise", "kab", "kyun", "kitna", "kitni"}
GREETINGS = {"hi", "hello", "hey", "salam", "assalam", "assalamualaikum", "aoa", "salaam"}
THANKS = {"thanks", "thank", "thx", "shukriya", "jazakallah"}
HELP = {"help", "confused", "explain", "huh"}
NEGATIONS = ("i didn't", "i did not", "i don't", "i do not", "i'm not", "i am not", "i haven't",
             "i have not", "i wasn't", "i was not")
AFFIRMATIONS = ("i did", "i do", "i am", "i have", "i was")


class RuleBrain:
    """Yes / no answers the question on screen; anything phrased as a question goes to the law search."""

    name = "rules"

    def route(self, text: str, ctx: Context) -> Turn:
        t = text.strip().lower()
        words = re.findall(r"[a-z']+", t)
        if not words:
            return Turn("unclear")
        if "?" in t or (words[0] in QUESTION_WORDS and len(words) > 3):
            return Turn("law", law_question=text.strip())
        first = words[0]
        if first in GREETINGS and len(words) <= 3:
            return Turn("chat", reply="Wa alaikum assalam!" if first.startswith(("salam", "assalam", "aoa", "salaam"))
                        else "Hello!")
        if first in THANKS:
            return Turn("chat", reply="You're welcome.")
        if first in HELP and len(words) <= 4:
            return Turn("chat", reply="Answer with yes or no. If you're unsure what a question means, ask me "
                                      "about it, for example \"what counts as a vehicle?\"")
        has_no = first in NO or t.startswith(NEGATIONS)
        has_yes = not has_no and (first in YES or t.startswith(AFFIRMATIONS))
        if ctx.pending and has_yes:
            return Turn("answer", answers={ctx.pending["id"]: True})
        if ctx.pending and has_no:
            return Turn("answer", answers={ctx.pending["id"]: False})
        return Turn("unclear")

    def answer_law(self, question: str, citations: list[dict], agent: Optional[str] = None) -> Optional[str]:
        return None

    def advise(self, question: str, facts: dict) -> Optional[str]:
        return None


# ----------------------------------------------------------------------------------------------
# Claude
# ----------------------------------------------------------------------------------------------
DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"    # Google's recommended Flash model (Oct 2026); GEMINI_MODEL overrides
# When Gemini is busy (503 / 429), retry briefly, then try these instead; GEMINI_FALLBACK_MODELS overrides (comma list)
GEMINI_FALLBACK_MODELS = ["gemini-3.6-flash", "gemini-3.5-flash-lite"]
GEMINI_BUSY_WAITS = (1.5, 3.0)                # seconds between retries on the same model
MAX_LAW_SECTIONS = 5

ROUTE_SYSTEM = """You are the routing step of SAHARA, an assistant that helps resident salaried \
taxpayers in Pakistan file their income tax return for tax year 2026 (1 July 2025 - 30 June 2026).

The app is asking the user yes / no questions. Decide what the user's message is and record it \
(with the route_message tool, or as JSON with the same fields):

- "answer": the message answers the question on screen, and possibly other open questions too \
(e.g. "I have a car but no property" answers both the vehicle and property questions). Put every \
question it clearly answers in `answers`, using only ids from the open-questions list. Never guess an \
answer the user did not give. Urdu / Roman Urdu answers count ("haan", "nahi", "ji").
- "law": the user asks something about tax, the law, a term, or what a question means. Put a clear, \
self-contained version of their question in `law_question`.
- "chat": greetings, thanks, or anything else. Put a short, friendly reply (one or two sentences) in \
`reply`; do not answer tax questions here and never state tax amounts or rates.
- "unclear": it may be an answer but you can't tell yes from no.

You never calculate tax and never decide which tax rule applies."""

LAW_SYSTEM = """You are SAHARA, explaining Pakistani income tax law (Income Tax Ordinance 2001 as \
amended up to 31 July 2025, tax year 2026) to a salaried person in plain English.

Answer the question using ONLY the numbered law sections provided. Cite them like [1], [2]. If the \
sections don't answer the question, say so plainly and suggest what to ask instead. Keep it under \
120 words. Do not calculate anyone's tax; the app's calculator does that. Do not invent sections, \
rates or thresholds that are not in the provided text."""

JOHN_DAYS_SYSTEM = """You are John Days, SAHARA's wealth statement advisor for salaried taxpayers in \
Pakistan (tax year 2026: 1 July 2025 - 30 June 2026). You help the user make their wealth statement (s.116) \
balance before they file, honestly.

You are given the result of a check done by code: the gap, the money in and out, findings (what probably \
causes the gap, with transaction ids and law sections) and tips (legal ways to pay less tax). Rules:
- Never invent or change a number; only use the figures given. Never do arithmetic beyond pointing at them.
- Never suggest hiding money, inventing expenses, or changing a figure just to make it balance. The fix is \
always to find the real missing or wrong item.
- When you mention the law, use only the sections given in the facts, and the law excerpts if provided.
- Be warm, short and specific: say what to do next, in plain English (under 150 words). Use the user's \
words if they wrote in Roman Urdu. Refer to highlighted transactions by date and amount.
- You are not a lawyer or tax adviser; for anything unusual, suggest a tax professional."""

ROUTE_TOOL = {
    "name": "route_message",
    "description": "Record what the user's message is.",
    "input_schema": {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": ["answer", "law", "chat", "unclear"]},
            "answers": {
                "type": "array",
                "items": {"type": "object",
                          "properties": {"question_id": {"type": "string"}, "value": {"type": "boolean"}},
                          "required": ["question_id", "value"]},
            },
            "law_question": {"type": "string"},
            "reply": {"type": "string"},
        },
        "required": ["kind"],
    },
}


# Gemini's structured-output schema (an OpenAPI subset: no "required" inside array items is fine)
GEMINI_ROUTE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "kind": {"type": "STRING", "enum": ["answer", "law", "chat", "unclear"]},
        "answers": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "question_id": {"type": "STRING"}, "value": {"type": "BOOLEAN"}},
            "required": ["question_id", "value"]}},
        "law_question": {"type": "STRING"},
        "reply": {"type": "STRING"},
    },
    "required": ["kind"],
}


def _why(e: Exception) -> str:
    """The API's own error message (status and reason), for the log. It never contains the user's message."""
    return f"{type(e).__name__}: {str(e)[:300]}"


class ModelBrain:
    """Shared by the AI brains: builds the prompts, checks the model's reply, falls back to the rules.
    Subclasses only make the API calls."""

    name = "model"

    def __init__(self, fallback: Optional[Brain] = None):
        self.fallback = fallback or RuleBrain()

    # the two API calls a brain must provide
    def _route_call(self, prompt: str) -> dict:
        raise NotImplementedError

    def _text_call(self, prompt: str, system: str = "") -> str:
        raise NotImplementedError

    def route(self, text: str, ctx: Context) -> Turn:
        open_list = "\n".join(f"- {qid}: {q}" for qid, q in ctx.open_questions.items()) or "(none)"
        on_screen = f'{ctx.pending["id"]}: {ctx.pending["text"]}' if ctx.pending else \
            "(none - the user is filling in the board of documents and figures)"
        prompt = (f"Question on screen: {on_screen}\n\nOpen questions:\n{open_list}\n\n"
                  f"User's message:\n<message>\n{redact(text)}\n</message>")
        try:
            data = self._route_call(prompt)
        except Exception as e:                     # network, key, quota, malformed reply ...
            log.warning("%s routing failed, using rules: %s", self.name, _why(e))
            return self.fallback.route(text, ctx)
        return self._turn(data if isinstance(data, dict) else {}, ctx)

    @staticmethod
    def _turn(data: dict, ctx: Context) -> Turn:
        kind = data.get("kind")
        if kind == "answer":
            answers = {a["question_id"]: bool(a["value"]) for a in data.get("answers") or []
                       if isinstance(a, dict) and a.get("question_id") in ctx.open_questions
                       and isinstance(a.get("value"), bool)}
            return Turn("answer", answers=answers) if answers else Turn("unclear")
        if kind == "law" and (data.get("law_question") or "").strip():
            return Turn("law", law_question=data["law_question"].strip()[:500])
        if kind == "chat" and (data.get("reply") or "").strip():
            return Turn("chat", reply=data["reply"].strip()[:600])
        return Turn("unclear")

    def answer_law(self, question: str, citations: list[dict], agent: Optional[str] = None) -> Optional[str]:
        if not citations:
            return None
        from orchestrator import AGENTS            # the agent's own instructions (salaried, business, freelancer)
        system = AGENTS[agent].system if agent in AGENTS else LAW_SYSTEM
        sections = "\n\n".join(
            f"[{c.get('index', i + 1)}] Section {c.get('section_id') or '?'}"
            f"{' - ' + c['section_title'] if c.get('section_title') else ''} "
            f"({c.get('source_document') or 'law'}):\n{c.get('text') or c.get('excerpt') or ''}"
            for i, c in enumerate(citations[:MAX_LAW_SECTIONS]))
        try:
            text = self._text_call(f"Law sections:\n{sections}\n\nQuestion: {redact(question)}", system=system).strip()
            return text or None
        except Exception as e:
            log.warning("%s law answer failed: %s", self.name, _why(e))
            return None


    def advise(self, question: str, facts: dict) -> Optional[str]:
        """John Days' reply: explain the wealth-statement check (computed by code) and answer the user."""
        try:
            text = self._text_call(
                f"Facts from the check (computed by code; never change these numbers):\n{json.dumps(facts)}\n\n"
                f"User's message:\n<message>\n{redact(question) or '(none - summarise the check)'}\n</message>",
                system=JOHN_DAYS_SYSTEM).strip()
            return text or None
        except Exception as e:
            log.warning("%s advice failed: %s", self.name, _why(e))
            return None


class ClaudeBrain(ModelBrain):
    """The Claude API (ANTHROPIC_API_KEY)."""

    name = "claude"

    def __init__(self, client: Any = None, model: Optional[str] = None, fallback: Optional[Brain] = None):
        super().__init__(fallback)
        if client is None:
            import anthropic                       # only needed when a key is set
            client = anthropic.Anthropic()         # reads ANTHROPIC_API_KEY
        self.client = client
        self.model = model or os.environ.get("SAHARA_MODEL", DEFAULT_MODEL)

    def _route_call(self, prompt: str) -> dict:
        msg = self.client.messages.create(
            model=self.model, max_tokens=400, system=ROUTE_SYSTEM,
            tools=[ROUTE_TOOL], tool_choice={"type": "tool", "name": "route_message"},
            messages=[{"role": "user", "content": prompt}],
        )
        return next(b.input for b in msg.content if getattr(b, "type", None) == "tool_use")

    def _text_call(self, prompt: str, system: str = "") -> str:
        msg = self.client.messages.create(model=self.model, max_tokens=700, system=system or LAW_SYSTEM,
                                          messages=[{"role": "user", "content": prompt}])
        return "".join(getattr(b, "text", "") for b in msg.content)


class GeminiBrain(ModelBrain):
    """The Google Gemini API (GEMINI_API_KEY). Same prompts; the routing reply is forced to JSON."""

    name = "gemini"

    def __init__(self, client: Any = None, model: Optional[str] = None, fallback: Optional[Brain] = None):
        super().__init__(fallback)
        if client is None:
            from google import genai               # pip install google-genai
            client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        self.client = client
        self.model = model or os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)

    def _config(self, system: str, json_reply: bool) -> Any:
        from google.genai import types
        if json_reply:
            return types.GenerateContentConfig(system_instruction=system, temperature=0,
                                               response_mime_type="application/json",
                                               response_schema=types.Schema.model_validate(GEMINI_ROUTE_SCHEMA))
        return types.GenerateContentConfig(system_instruction=system, temperature=0.2)

    def _route_call(self, prompt: str) -> dict:
        r = self.client.models.generate_content(model=self.model, contents=prompt,
                                                config=self._config(ROUTE_SYSTEM, json_reply=True))
        return json.loads(r.text or "{}")

    def _text_call(self, prompt: str, system: str = "") -> str:
        config = self._config(system or LAW_SYSTEM, json_reply=False)
        return self._busy_safe(lambda model: self.client.models.generate_content(
            model=model, contents=prompt, config=config).text or "")

    def _models(self) -> list[str]:
        extra = os.environ.get("GEMINI_FALLBACK_MODELS")
        fallbacks = [m.strip() for m in extra.split(",") if m.strip()] if extra is not None else GEMINI_FALLBACK_MODELS
        return [self.model] + [m for m in fallbacks if m != self.model]

    def _busy_safe(self, call):
        """Gemini at high demand answers 503 UNAVAILABLE (or 429): wait and retry, then try the fallback models.
        Any other error (bad key, bad request) is raised at once."""
        last: Optional[Exception] = None
        for model in self._models():
            for wait in (0.0, *GEMINI_BUSY_WAITS):
                if wait:
                    time.sleep(wait)
                try:
                    return call(model)
                except Exception as e:
                    if not _busy(e):
                        raise
                    last = e
                    log.warning("gemini %s busy, retrying: %s", model, _why(e))
        raise last if last else RuntimeError("no Gemini model available")


def _busy(e: Exception) -> bool:
    t = f"{type(e).__name__} {e}"
    return any(k in t for k in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "overloaded", "high demand"))


# ----------------------------------------------------------------------------------------------
# Choosing the brain
# ----------------------------------------------------------------------------------------------
def load_env(path) -> None:
    """Read KEY=value lines from backend/.env into the environment (existing variables win)."""
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


class SaharaBrain:
    """The father agent's brain. The router decides what a message is (no LLM); the answer model (Gemini or
    Claude) only writes law answers from the sections DRAG found, and John Days' explanations."""

    def __init__(self, router: Any, writer: Optional[Brain] = None):
        self.router = router
        self.writer = writer
        self.name = f"{router.name}+{writer.name}" if writer else router.name

    def route(self, text: str, ctx: Context) -> Turn:
        return self.router.route(text, ctx)

    def answer_law(self, question: str, citations: list[dict], agent: Optional[str] = None) -> Optional[str]:
        return self.writer.answer_law(question, citations, agent) if self.writer else None

    def advise(self, question: str, facts: dict) -> Optional[str]:
        return self.writer.advise(question, facts) if self.writer else None


def make_brain() -> Brain:
    """Routing by router.py (rules now, the trained classifier later); answers by Gemini if GEMINI_API_KEY is set,
    else Claude if ANTHROPIC_API_KEY is set, else none (law questions then show the sections found)."""
    from router import make_router
    writer: Optional[Brain] = None
    for key, cls in (("GEMINI_API_KEY", GeminiBrain), ("ANTHROPIC_API_KEY", ClaudeBrain)):
        if os.environ.get(key):
            try:
                writer = cls()
                break
            except Exception as e:                 # SDK not installed, bad key format ...
                log.warning("%s unavailable: %s", cls.name, e)
    return SaharaBrain(make_router(), writer)


__all__ = ["Brain", "ClaudeBrain", "GeminiBrain", "Context", "RuleBrain", "SaharaBrain", "Turn", "make_brain",
           "load_env", "redact"]

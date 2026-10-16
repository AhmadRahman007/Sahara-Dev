"""Run with:  python -m pytest -q   (from the backend folder)"""
import copy
import json

import pytest
from fastapi.testclient import TestClient

import main  # sets up the import paths for tax-Calculations and DRAG

from brains import Context, GeminiBrain, RuleBrain, SaharaBrain, make_brain, redact
from law import DragLawSearch

GOLDEN = json.loads((main.ROOT / "tax-Calculations" / "golden_form.json").read_text())


class FakeLaw:
    def __init__(self):
        self.calls = []

    def search(self, question):
        self.calls.append(question)
        return {"available": True, "answer": None,
                "citations": [{"index": 1, "chunk_id": "ordinance:61", "section_id": "61",
                               "excerpt": "Charitable donations ..."}]}


class Client(TestClient):
    law: FakeLaw


@pytest.fixture
def client():
    law = FakeLaw()
    c = Client(main.create_app(brain=RuleBrain(), law=law))
    c.law = law
    return c


def say(client: TestClient, state, text="", **extra):
    r = client.post("/message", json={"text": text, "state": state, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def answer_all(client: Client, answers: dict) -> dict:
    """Walk the whole yes / no script, answering from `answers` (keyed by question id)."""
    out = say(client, {})
    while out["route"] == "intake":
        qid = out["question"]["id"]
        out = say(client, out["state"], "yes" if answers[qid] else "no")
    return out


GOLDEN_ANSWERS = {f"gates.{k}": v for k, v in GOLDEN["gates"].items()} | \
                 {f"answers.{k}": v for k, v in GOLDEN["answers"].items()}


# --- Starting and asking ------------------------------------------------------------------
def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_first_message_asks_the_first_gate(client):
    out = say(client, {})
    assert out["route"] == "intake" and out["question"]["id"] == "gates.resident"


def test_yes_is_recorded_and_next_question_asked(client):
    out = say(client, say(client, {})["state"], "yes")
    assert out["state"]["form"]["gates"]["resident"] is True
    assert out["question"]["id"] == "gates.pensioner"


def test_unclear_answer_reasks(client):
    s = say(client, {})["state"]
    out = say(client, s, "banana")
    assert out["route"] == "intake" and out["question"]["id"] == "gates.resident"
    assert out["state"]["form"]["gates"] == {}


def test_out_of_scope_gate_hands_off(client):
    out = say(client, say(client, {})["state"], "no")          # not resident
    assert out["route"] == "handoff" and out["handoff_reason"]
    assert say(client, out["state"], "hello")["route"] == "handoff"


def test_follow_up_only_when_filed_last_year(client):
    out = answer_all(client, GOLDEN_ANSWERS)
    assert out["state"]["form"]["answers"]["filed_on_time"] is True
    no_filing = dict(GOLDEN_ANSWERS, **{"answers.filed_last_year": False})
    out = answer_all(client, no_filing)
    assert "filed_on_time" not in out["state"]["form"]["answers"]


# --- Law questions: about the question on screen here, anything else in Vakil ----------------------------
def test_question_about_the_question_on_screen_is_answered_and_comes_back(client):
    s = say(client, say(client, {})["state"], "yes")["state"]      # now on gates.pensioner
    out = say(client, s, "Does this include a pension from abroad?")
    assert out["route"] == "law"
    assert out["law"]["citations"][0]["section_id"] == "61"
    assert out["question"]["id"] == "gates.pensioner"               # picks up where it left off
    assert client.law.calls == ["Are you retired or receiving a pension? Does this include a pension from abroad?"]
    assert out["state"] == s                                        # nothing recorded


def test_other_law_questions_are_sent_to_vakil(client):
    s = say(client, say(client, {})["state"], "yes")["state"]
    out = say(client, s, "Can I claim a tax credit for donations?")
    assert out["route"] == "chat" and "Vakil" in out["reply"]
    assert out["vakil"] == {"question": "Can I claim a tax credit for donations?"}   # the button opens Vakil with it
    assert out["question"]["id"] == "gates.pensioner" and out["state"] == s
    assert client.law.calls == []                                   # not searched in the filing chat


# --- The board ------------------------------------------------------------------------------------
def test_all_questions_answered_opens_board(client):
    out = answer_all(client, GOLDEN_ANSWERS)
    assert out["route"] == "board"
    fields = {m["field"] for m in out["board"]["missing"]}
    assert "employers" in fields and "vehicles" in fields and "wealth" in fields


def test_board_with_golden_form_calculates(client):
    s = answer_all(client, GOLDEN_ANSWERS)["state"]
    out = say(client, s, kind="form", form=GOLDEN)
    assert out["route"] == "calculator"
    assert out["result"]["tax"]["balance"] == -47_185
    assert out["result"]["wealth"]["status"] == "balanced"
    assert "47,185" in out["reply"]
    assert out["result"]["draft"]["balance"] == -47_185 and out["result"]["draft"]["documents"]


def test_board_needs_confirmation_first(client):
    s = answer_all(client, GOLDEN_ANSWERS)["state"]
    out = say(client, s, kind="form", form=dict(GOLDEN, confirmed=False))
    assert out["route"] == "confirm" and out["result"]["summary"]


def test_board_incomplete_lists_missing(client):
    s = answer_all(client, GOLDEN_ANSWERS)["state"]
    partial = copy.deepcopy(GOLDEN)
    del partial["employers"][0]["tax_deducted"]
    out = say(client, s, kind="form", form=partial)
    assert out["route"] == "board"
    assert "employers[0].tax_deducted" in {m["field"] for m in out["board"]["missing"]}


def test_board_bad_shape_reports_errors(client):
    s = answer_all(client, GOLDEN_ANSWERS)["state"]
    out = say(client, s, kind="form", form=dict(GOLDEN, salary=5))
    assert out["route"] == "board" and out["board"]["errors"]


def test_chat_answers_override_the_board(client):
    # The board says "no vehicles" but the user answered yes in the chat: the chat wins
    s = answer_all(client, GOLDEN_ANSWERS)["state"]
    board = copy.deepcopy(GOLDEN)
    board["answers"]["vehicles"] = False
    out = say(client, s, kind="form", form=board)
    assert out["route"] == "calculator"


def test_greeting_replies_and_comes_back(client):
    s = say(client, {})["state"]
    out = say(client, s, "salam")
    assert out["route"] == "chat" and "Wa alaikum" in out["reply"]
    assert out["question"]["id"] == "gates.resident" and out["state"] == s


def test_confirm_then_calculate(client):
    s = answer_all(client, GOLDEN_ANSWERS)["state"]
    out = say(client, s, kind="form", form=dict(GOLDEN, confirmed=False))
    assert out["route"] == "confirm" and out["state"]["phase"] == "confirm"
    out = say(client, out["state"], kind="form", form=GOLDEN)
    assert out["route"] == "calculator" and out["state"]["phase"] == "calculated"


def test_board_before_questions_is_refused(client):
    out = say(client, {}, kind="form", form=GOLDEN)
    assert out["route"] == "intake" and out["question"]["id"] == "gates.resident"


def test_resume_on_board_shows_board(client):
    s = answer_all(client, GOLDEN_ANSWERS)["state"]
    out = say(client, s)
    assert out["route"] == "board" and out["board"]["answers"]["vehicles"] is True


def test_question_during_board_goes_to_law(client):
    s = answer_all(client, GOLDEN_ANSWERS)["state"]
    out = say(client, s, "What counts as a medical allowance?")
    assert out["route"] == "law" and out["question"] is None


# --- Pieces -----------------------------------------------------------------------------------------
PENDING = {"id": "answers.filed_last_year", "text": "Did you file a tax return last year?"}
CTX = Context("questions", PENDING, {"answers.filed_last_year": PENDING["text"],
                                     "answers.vehicles": "Do you own ... a vehicle?",
                                     "answers.property": "Do you own ... any property?"})


@pytest.mark.parametrize("text, kind, value", [
    ("yes", "answer", True), ("Haan ji", "answer", True), ("no", "answer", False),
    ("nahi", "answer", False), ("I didn't", "answer", False), ("I did, last year", "answer", True),
    ("What is a tax credit?", "law", None), ("how is rent taxed in pakistan", "law", None),
    ("hello", "chat", None), ("thanks!", "chat", None),
    ("", "unclear", None), ("maybe", "unclear", None),
])
def test_rule_brain(text, kind, value):
    t = RuleBrain().route(text, CTX)
    assert t.kind == kind
    assert t.answers == ({} if value is None else {"answers.filed_last_year": value})


def test_law_search_unavailable_does_not_crash():
    class Broken:
        def retrieve(self, *a, **k):
            raise ConnectionError("Ollama is not running")
    out = DragLawSearch(retriever=Broken()).search("anything")
    assert out["available"] is False and out["citations"] == []


# --- Gemini, the answer model (with a fake API client: no key or network needed) --------------------
class Block:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeGemini:
    def __init__(self, text="", fail=False):
        self.text, self.fail, self.calls = text, fail, []
        self.models = self

    def generate_content(self, model, contents, config):
        self.calls.append({"contents": contents, "config": config})
        if self.fail:
            raise ConnectionError("no network")
        return Block(text=self.text)


def gemini_app(text="", fail=False):
    """The father agent with the keyword rules routing and Gemini writing (the app uses the trained router)."""
    fake, law = FakeGemini(text, fail), FakeLaw()
    c = Client(main.create_app(brain=SaharaBrain(RuleBrain(), GeminiBrain(client=fake, model="test")), law=law))
    c.law = law
    return c, fake


def vakil(client, text, state=None):
    return say(client, state or {}, text, kind="vakil")


def test_law_question_is_answered_from_drag_sections():
    c, fake = gemini_app(text="Yes, donations to approved bodies give a tax credit [1].")
    out = vakil(c, "do donations reduce my tax?")
    assert out["route"] == "vakil" and out["reply"].startswith("Yes, donations")
    assert c.law.calls == ["do donations reduce my tax?"]
    assert "Charitable donations" in fake.calls[-1]["contents"]                # the answer is built from DRAG
    assert out["law"]["citations"]


def test_gemini_failure_shows_the_sections():
    c, _ = gemini_app(fail=True)
    out = vakil(c, "what is a tax credit?")
    assert out["route"] == "vakil" and out["reply"].startswith("Here are the sections")
    assert out["law"]["citations"]


def test_personal_details_never_reach_gemini():
    c, fake = gemini_app(text="ok")
    vakil(c, "what tax applies? my cnic is 35202-1234567-1, call 0300 1234567, a@b.com")
    sent = fake.calls[-1]["contents"]
    assert "35202" not in sent and "1234567" not in sent and "a@b.com" not in sent


def test_redact():
    assert redact("IBAN PK36SCBL0000001123456702 NTN 1234567-8") == "IBAN [IBAN] NTN [NTN]"


def test_wealth_statement_needed_before_summary(client):
    s = answer_all(client, GOLDEN_ANSWERS)["state"]
    out = say(client, s, kind="form", form={k: v for k, v in GOLDEN.items() if k != "wealth"})
    assert out["route"] == "board"
    assert [m["field"] for m in out["board"]["missing"]] == ["wealth"]


def test_brain_chosen_from_keys(monkeypatch):
    for k in ("GEMINI_API_KEY", "SAHARA_ROUTER"):
        monkeypatch.delenv(k, raising=False)
    assert make_brain().name == "sahara-router"                # routing by the trained classifier, no answer model
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert make_brain().name == "sahara-router+gemini"         # answers by Gemini
    monkeypatch.setenv("SAHARA_ROUTER", "rules")
    assert make_brain().name == "rules+gemini"                 # the keyword rules on request


def test_routing_never_uses_the_llm_and_gemini_writes_law_answers():
    fake, law = FakeGemini(text="Medical allowance is exempt up to 10% of basic [1]."), FakeLaw()
    c = Client(main.create_app(brain=SaharaBrain(RuleBrain(), GeminiBrain(client=fake, model="test")), law=law))
    st = say(c, {})["state"]
    out = say(c, st, "haan")                                   # an answer: routed by the rules
    assert out["route"] == "intake" and out["state"]["form"]["gates"] == {"resident": True}
    assert fake.calls == []                                    # the LLM was not asked to route
    out = vakil(c, "Is my medical allowance taxable?")
    assert out["route"] == "vakil" and out["reply"].startswith("Medical allowance is exempt")
    sent = fake.calls[0]["contents"]                           # one call: the sections found + the question
    assert len(fake.calls) == 1 and sent.startswith("Law sections:") and "Is my medical allowance taxable?" in sent


# --- Nisaab, the wealth statement advisor (kind = "wealth") ------------------------------------
WS = {"accounts": [{"name": "Meezan ••6702", "opening": 500000, "closing": 1400000}],
      "assets": [{"head": "precious_possession", "description": "Gold", "opening": 300000, "closing": 300000}],
      "totals": {"salary": 2400000, "exp_other": 1200000, "zakat": 12500, "donation": 20000,
                 "cash_withdrawal": 267500}}


def wealth(client, ws, text=""):
    return say(client, {}, text, kind="wealth", wealth=ws)


def test_nisaab_greets_before_statements(client):
    out = wealth(client, {})
    assert out["route"] == "wealth" and "Nisaab" in out["reply"] and out["wealth"] is None


def test_nisaab_balanced_with_handover(client):
    out = wealth(client, WS)
    w = out["wealth"]
    assert w["status"] == "balanced" and w["gap"] == 0
    assert w["handover"]["wealth"]["assets"][0]["closing"] == 1400000
    assert "balances" in out["reply"]
    tip_sections = {s["section"] for t in w["tips"] for s in t["sections"]}
    assert {"60", "61"} <= tip_sections
    assert w["tips"][0]["law"][0]["section_id"] == "61"          # law text from DRAG attached (fake here)


def test_nisaab_highlights_unexplained_money(client):
    ws = dict(WS, accounts=[{"name": "Meezan ••6702", "opening": 500000, "closing": 1900000}],
              totals=dict(WS["totals"], unexplained_in=500000),
              review=[{"id": "t9", "date": "2026-02-10", "description": "IBFT from M Aslam", "amount": 500000,
                       "direction": "in", "category": "unexplained_in", "flag": "from whom?"}])
    out = wealth(client, ws)
    assert out["wealth"]["status"] == "needs_explaining"
    assert out["wealth"]["findings"][0]["txn_ids"] == ["t9"]
    assert "highlighted 1 transaction" in out["reply"]


def test_nisaab_uses_the_ai_to_explain():
    c, fake = gemini_app(text="Your statement balances. Claim your Zakat under section 60.")
    out = wealth(c, WS, "kya mera statement theek hai?")
    assert out["reply"].startswith("Your statement balances")
    sent = fake.calls[-1]["contents"]
    assert '"status": "balanced"' in sent and "kya mera statement" in sent
    assert "Nisaab" in fake.calls[-1]["config"].system_instruction


def test_nisaab_does_not_touch_the_filing_conversation(client):
    s = say(client, {})["state"]
    out = say(client, s, kind="wealth", wealth=WS)
    assert out["route"] == "wealth" and out["state"]["form"] == s["form"]      # answers untouched


# --- Gemini busy (503 / 429): retry, then the fallback models --------------------------------------------
class BusyGemini:
    """Fails with Google's 'high demand' error a number of times, or for some models."""
    def __init__(self, busy_times=0, busy_models=(), other_error=False):
        self.busy_times, self.busy_models, self.other_error, self.calls = busy_times, set(busy_models), other_error, []
        self.models = self

    def generate_content(self, model, contents, config):
        self.calls.append(model)
        if self.other_error:
            raise ValueError("400 INVALID_ARGUMENT: API key not valid")
        if model in self.busy_models or len(self.calls) <= self.busy_times:
            raise RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand.")
        return Block(text=f"answer from {model}")


def test_gemini_busy_is_retried_then_falls_back(monkeypatch):
    import brains
    monkeypatch.setattr(brains, "GEMINI_BUSY_WAITS", (0.0, 0.0))
    monkeypatch.delenv("GEMINI_FALLBACK_MODELS", raising=False)
    cites = [{"index": 1, "section_id": "61", "text": "Charitable donations ..."}]
    fake = BusyGemini(busy_times=1)                                   # busy once, then fine
    assert GeminiBrain(client=fake, model="main").answer_law("q?", cites) == "answer from main"
    assert fake.calls == ["main", "main"]
    fake = BusyGemini(busy_models={"main"})                           # main always busy: the fallback answers
    out = GeminiBrain(client=fake, model="main").answer_law("q?", cites)
    assert out == f"answer from {brains.GEMINI_FALLBACK_MODELS[0]}" and fake.calls.count("main") == 3
    fake = BusyGemini(other_error=True)                               # a real error: no retries, sources shown
    assert GeminiBrain(client=fake, model="main").answer_law("q?", cites) is None and fake.calls == ["main"]


# --- a law question about the question on screen gets that question as context ----------------------------------
def test_a_question_about_the_question_on_screen_gets_it_as_context():
    c, fake = gemini_app(text="Each employer deducts tax as if theirs were your only salary [1].")
    law = c.law
    st = answer_all_until(c, "answers.changed_jobs")
    out = say(c, st, "ussy kya farq parega?")
    on_screen = "Did you change jobs or work for more than one employer?"
    assert law.calls[-1].startswith(on_screen)                          # the search knows what "ussy" is
    sent = fake.calls[-1]["contents"]
    assert on_screen in sent and "ussy kya farq parega?" in sent        # so does Gemini, with the user's words
    assert out["question"]["id"] == "answers.changed_jobs"              # and the question is asked again
    n = len(law.calls)
    out = say(c, st, "Is my medical allowance taxable?")                # unrelated: Vakil's job, not searched here
    assert out["vakil"] and len(law.calls) == n


def answer_all_until(client, qid):
    out = say(client, {})
    while out["question"]["id"] != qid:
        q = out["question"]["id"]
        out = say(client, out["state"], "yes" if q in ("gates.resident", "answers.filed_last_year") else "no")
    return out["state"]


# --- Vakil, the tax-law assistant (kind = "vakil") -----------------------------------------------------
def test_vakil_greets_and_remembers_the_conversation():
    c, fake = gemini_app(text="A plot held 2 years is taxed at ... [1].")
    out = vakil(c, "")
    assert "Vakil" in out["reply"] and out["state"] == {"history": []}
    out = vakil(c, "I sold a plot I bought in 2023, how much tax?")
    assert out["state"]["history"][0]["q"].startswith("I sold a plot")
    out = vakil(c, "and if I'm a non filer?", out["state"])                     # a follow-up
    assert c.law.calls[-1] == "I sold a plot I bought in 2023, how much tax? and if I'm a non filer?"
    sent = fake.calls[-1]["contents"]
    assert "Earlier in this conversation" in sent and "I sold a plot" in sent    # Gemini sees the conversation
    assert len(out["state"]["history"]) == 2


def test_vakil_new_question_is_searched_alone_and_history_is_capped():
    c, _ = gemini_app(text="ok [1].")
    st = {"history": [{"q": f"question number {i} about tax", "a": "ok"} for i in range(4)]}
    out = vakil(c, "How is rental income from a house taxed in Pakistan?", st)
    assert c.law.calls[-1] == "How is rental income from a house taxed in Pakistan?"   # not a follow-up
    assert len(out["state"]["history"]) == 4 and out["state"]["history"][-1]["q"].startswith("How is rental")


def test_vakil_small_talk_is_not_searched(client):
    out = say(client, {}, "thanks!", kind="vakil")
    assert out["route"] == "vakil" and out["law"] is None and client.law.calls == []

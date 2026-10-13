"""Run with:  python -m pytest -q   (from the backend folder)"""
import copy
import json

import pytest
from fastapi.testclient import TestClient

import main  # sets up the import paths for tax-Calculations and DRAG
from conversation import RuleDecider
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
    c = Client(main.create_app(law=law))
    c.law = law
    return c


def say(client: Client, state, text="", **extra):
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


# --- Questions go to DRAG, then back to the intake ----------------------------------------------
def test_question_goes_to_law_and_comes_back(client):
    s = say(client, say(client, {})["state"], "yes")["state"]      # now on gates.pensioner
    out = say(client, s, "Can I claim a tax credit for donations?")
    assert out["route"] == "law"
    assert out["law"]["citations"][0]["section_id"] == "61"
    assert out["question"]["id"] == "gates.pensioner"               # picks up where it left off
    assert client.law.calls == ["Can I claim a tax credit for donations?"]
    assert out["state"] == s                                        # nothing recorded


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


def test_question_during_board_goes_to_law(client):
    s = answer_all(client, GOLDEN_ANSWERS)["state"]
    out = say(client, s, "What counts as a medical allowance?")
    assert out["route"] == "law" and out["question"] is None


# --- Pieces -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, kind, value", [
    ("yes", "answer", True), ("Haan ji", "answer", True), ("no", "answer", False),
    ("nahi", "answer", False), ("I didn't", "answer", False), ("I did, last year", "answer", True),
    ("What is a tax credit?", "question", None), ("how is rent taxed in pakistan", "question", None),
    ("", "unclear", None), ("maybe", "unclear", None),
])
def test_rule_decider(text, kind, value):
    d = RuleDecider().decide(text, "Did you file a tax return last year?")
    assert d.kind == kind and d.value == value


def test_law_search_unavailable_does_not_crash():
    class Broken:
        def retrieve(self, *a, **k):
            raise ConnectionError("Ollama is not running")
    out = DragLawSearch(retriever=Broken()).search("anything")
    assert out["available"] is False and out["citations"] == []

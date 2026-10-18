"""The father agent's trained router (classifier.py). Run with:  python -m pytest -q   (from the backend folder)"""
import json

import pytest
from fastapi.testclient import TestClient

import main  # sets up the import paths for tax-Calculations and DRAG
from brains import Context, RuleBrain
from classifier import CLARIFY_QUERY, MODEL_PATH, TOPICS, ClassifierRouter, TextClassifier, load_router
from form import GATES, QUESTIONS
from intake import FOLLOW_UPS
from test_message import FakeLaw, say

ALL_IDS = {f"gates.{k}" for k in GATES} | {f"answers.{k}" for k in QUESTIONS} | {f"answers.{k}" for k in FOLLOW_UPS}


@pytest.fixture(scope="module")
def router():
    return ClassifierRouter(MODEL_PATH)


def ctx(pending, *more):
    ids = [pending, *more]
    return Context("questions", {"id": pending, "text": "question text"}, {q: "question text" for q in ids})


def test_the_model_file_is_in_the_repository():
    m = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    assert m["labels"] == ["yes", "no", "law", "clarify", "greeting", "thanks", "unclear", "offtopic"]
    assert len(m["features"]) > 5000


def test_probabilities_are_a_distribution(router):
    for text in ("yes", "kya bonus pe tax lagta hai", "", "!!!", "x" * 5000):
        p = router.model.proba(text)
        assert abs(sum(p.values()) - 1) < 1e-9 and all(0 <= v <= 1 for v in p.values())


def test_every_question_has_a_topic_and_a_clarify_query():
    """If a question is added to tax-Calculations/form.py, the router must learn about it too."""
    assert set(CLARIFY_QUERY) == ALL_IDS
    assert set(TOPICS) == ALL_IDS


@pytest.mark.parametrize("text, kind, value", [
    ("yes", "answer", True), ("Haan ji", "answer", True), ("no", "answer", False), ("nahi", "answer", False),
    ("I didn't", "answer", False), ("I did, last year", "answer", True), ("ji bilkul", "answer", True),
    ("main filer hoon", "answer", True), ("never filed before", "answer", False),
    ("What is a tax credit?", "law", None), ("how is rent taxed in pakistan", "law", None),
    ("kya bonus pe tax lagta hai", "law", None),
    ("hello", "chat", None), ("thanks!", "chat", None), ("tell me a joke", "chat", None),
    ("", "unclear", None), ("maybe", "unclear", None), ("pata nahi", "unclear", None), ("I don't know", "unclear", None),
])
def test_routes_like_the_rules_and_better(router, text, kind, value):
    t = router.route(text, ctx("answers.filed_last_year", "answers.vehicles", "answers.property"))
    assert t.kind == kind, (text, t, router.last)
    assert t.answers == ({} if value is None else {"answers.filed_last_year": value})


def test_one_message_answers_several_questions(router):
    t = router.route("I have a car but no property", ctx("answers.vehicles", "answers.property", "answers.loans"))
    assert t.kind == "answer" and t.answers == {"answers.vehicles": True, "answers.property": False}
    t = router.route("gari hai lekin plot nahi", ctx("answers.vehicles", "answers.property"))
    assert t.answers == {"answers.vehicles": True, "answers.property": False}


def test_a_clause_about_another_question_does_not_answer_the_one_on_screen(router):
    t = router.route("no bonus but I did change jobs",
                     ctx("answers.changed_jobs", "answers.bonus_or_arrears"))
    assert t.answers == {"answers.changed_jobs": True, "answers.bonus_or_arrears": False}


def test_one_sentence_never_answers_other_questions(router):
    """'my mother gave me gold' is about the gift: it must not also answer the gold question."""
    t = router.route("my mother gave me gold", ctx("answers.gifts", "answers.other_assets"))
    assert t.answers == {"answers.gifts": True}


def test_closed_questions_are_never_answered(router):
    t = router.route("nahi, gari bhi nahi hai", ctx("answers.property", "answers.loans"))  # vehicles: answered
    assert t.answers == {"answers.property": False}


def test_risky_answers_are_asked_again(router):
    """Never record an answer the message doesn't clearly give: these are asked again."""
    c = ctx("answers.filed_last_year")
    for text in ("i filed it late but i filed",       # the clauses disagree about the same question
                 "i dont know", "I don't know", "pata nahi", "not sure, maybe", "mujhe yaad nahi"):
        t = router.route(text, c)
        assert t.kind == "unclear", (text, t, router.last)
    # looks like "I have" but is negated: a no, or asked again, never a yes
    for text in ("I havent", "i havent", "never did"):
        assert router.route(text, c).answers.get("answers.filed_last_year") is not True


def test_questions_about_the_topic_go_to_the_law(router):
    for text in ("does a motorcycle count", "am I a resident if I worked in Dubai for 4 months?",
                 "I have a car, do I pay tax on it every year?"):
        t = router.route(text, ctx("answers.vehicles"))
        assert t.kind == "law" and t.law_question == text


def test_what_do_you_mean_searches_the_law_about_the_question(router):
    t = router.route("samajh nahi aaya", ctx("gates.resident"))
    assert t.kind == "law" and "183 days" in t.law_question
    t = router.route("what do you mean?", Context("board", None, {}))
    assert t.kind == "chat" and "yes / no" in t.reply


def test_no_answers_when_no_question_is_on_screen(router):
    assert router.route("yes", Context("board", None, {})).kind == "unclear"


def test_greetings_get_the_right_reply(router):
    assert router.route("assalam o alaikum", ctx("gates.resident")).reply == "Wa alaikum assalam!"
    assert router.route("allah hafiz", ctx("gates.resident")).reply.startswith("Allah Hafiz")


def test_missing_or_damaged_model_falls_back_to_the_rules(tmp_path, monkeypatch):
    import router as router_module
    assert load_router(tmp_path / "missing.json") is None
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert load_router(bad) is None
    monkeypatch.setattr(router_module, "MODEL_PATH", tmp_path / "missing.json")
    monkeypatch.delenv("SAHARA_ROUTER", raising=False)
    assert isinstance(router_module.make_router(), RuleBrain)


def test_the_whole_conversation_with_the_classifier():
    """The father agent with SAHARA's router: Roman Urdu answers, two answers at once, a question in between."""
    law = FakeLaw()
    from brains import SaharaBrain
    c = TestClient(main.create_app(brain=SaharaBrain(ClassifierRouter(MODEL_PATH)), law=law))
    out = say(c, {})
    assert out["question"]["id"] == "gates.resident"
    for text in ("ji haan", "nahi", "sirf salary hai", "nothing abroad"):     # the four gates
        out = say(c, out["state"], text)
    assert out["state"]["form"]["gates"] == {"resident": True, "pensioner": False, "business_or_freelance": False,
                                            "foreign_over_limit": False}
    out = say(c, out["state"], "kya matlab?")                                  # clarify: the law about the question
    assert out["route"] == "law" and law.calls[-1] == CLARIFY_QUERY["answers.filed_last_year"]
    assert out["question"]["id"] == "answers.filed_last_year"
    for text in ("haan kiya tha", "on time", "same company all year", "no bonus"):
        out = say(c, out["state"], text)
    out = say(c, out["state"], "shadi shuda hoon")
    assert out["question"]["id"] == "answers.vehicles"
    out = say(c, out["state"], "I have a car but no property")               # two answers at once
    assert out["state"]["form"]["answers"]["vehicles"] is True
    assert out["state"]["form"]["answers"]["property"] is False
    assert out["question"]["id"] == "answers.other_income" and "2 questions" in out["reply"]


def test_inference_matches_the_saved_model_exactly(router):
    """Spot-check the plain-Python maths: the same message always gives the same probabilities."""
    m = TextClassifier(MODEL_PATH)
    assert m.proba("Haan ji") == router.model.proba("Haan ji")


def test_one_sentence_about_another_question_is_not_this_ones_answer(router):
    """'I have a car' while asked about filing, 'lived abroad all year' on the resident gate: asked again, never
    recorded as the answer to the question on screen."""
    for text, pending, other in (("I have a car", "answers.filed_last_year", "answers.vehicles"),
                                 ("no plot", "answers.filed_last_year", "answers.property"),
                                 ("I am not married", "answers.changed_jobs", "answers.married_or_children"),
                                 ("I have lived abroad all year", "gates.resident", "gates.foreign_over_limit")):
        t = router.route(text, ctx(pending, other))
        assert t.kind == "unclear", (text, t)

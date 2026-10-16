"""The orchestrator and its law agents. Run with:  python -m pytest -q   (from the backend folder)"""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import main  # sets up the import paths for tax-Calculations and DRAG
from audience import allowed
from brains import RuleBrain, SaharaBrain
from law import DragLawSearch
from orchestrator import AGENTS, MODEL_PATH, Orchestrator
from test_message import say


@pytest.fixture(scope="module")
def orch():
    return Orchestrator(MODEL_PATH)


@pytest.mark.parametrize("question, agent", [
    ("I work on Upwork, how much tax do I pay?", "freelancer"),
    ("YouTube ki earning pe tax hai?", "freelancer"),
    ("meri dukaan hai kitna tax dena parta hai", "business"),
    ("What is the minimum tax on a company's turnover?", "business"),
    ("Is my medical allowance taxable?", "salaried"),
    ("bonus pe tax kaise lagta hai", "salaried"),
    ("What is a filer?", "general"),
    ("plot khareedne pe kitna tax hai", "general"),
])
def test_picks_the_agent(orch, question, agent):
    assert orch.pick(question)[0].name == agent


def test_without_a_model_everything_goes_to_the_general_agent(tmp_path):
    o = Orchestrator(tmp_path / "missing.json")
    assert o.pick("I work on Upwork")[0].name == "general" and o.name == "general-only"


def test_every_agent_filter_is_known_to_drag():
    for a in AGENTS.values():
        allowed({}, a.audience)                      # raises for an unknown audience


class FakeRetriever:
    def __init__(self):
        self.calls = []

    def retrieve(self, query, **kw):
        self.calls.append(kw)
        chunk = SimpleNamespace(chunk_id="ordinance:1", text="Export of IT services ...", needs_verification=False,
                                metadata={"source_document": "Income Tax Ordinance 2001", "resolved_section": "154A"})
        return SimpleNamespace(chunks=[chunk])


def test_the_search_uses_the_agents_filter_and_reports_the_agent(orch):
    r = FakeRetriever()
    law = DragLawSearch(retriever=r, orchestrator=orch)
    out = law.search("Is my Fiverr income taxable in Pakistan?")
    assert r.calls[-1]["agent"] == "freelancer"
    assert "ordinance:154A(1):1376" in r.calls[-1]["pin_ids"]           # the export-of-services rules
    assert out["agent"]["name"] == "freelancer" and out["agent"]["title"] == "Freelancer agent"
    assert "salaried people only" in out["note"]
    out = law.search("What is a filer?")
    assert r.calls[-1]["agent"] is None and out["agent"]["name"] == "general" and out["note"] is None
    law.search("anything", agent="salaried")        # forced (e.g. by John Days)
    assert r.calls[-1]["agent"] == "salaried"


class WriterSpy(RuleBrain):
    name = "spy"

    def __init__(self):
        self.agents = []

    def answer_law(self, question, citations, agent=None, context=None):
        self.agents.append(agent)
        self.contexts = getattr(self, "contexts", []) + [context]
        return "Freelance export income is taxed at a reduced final rate [1]."


def test_the_father_agent_answers_through_the_chosen_agent(orch):
    writer = WriterSpy()
    law = DragLawSearch(retriever=FakeRetriever(), orchestrator=orch)
    c = TestClient(main.create_app(brain=SaharaBrain(RuleBrain(), writer), law=law))
    out = say(c, say(c, {})["state"], "How are Upwork earnings taxed?")
    assert out["route"] == "law" and writer.agents == ["freelancer"]
    assert out["law"]["agent"]["name"] == "freelancer"
    assert "salaried people only" in out["reply"]                       # the agent's note, added by code
    assert out["question"]["id"] == "gates.resident"                     # then back to the question on screen


def test_the_answer_model_gets_the_agents_instructions():
    from brains import GeminiBrain
    sent = []

    class Fake:
        class models:
            @staticmethod
            def generate_content(model, contents, config):
                sent.append(config.system_instruction)
                return SimpleNamespace(text="ok")
    GeminiBrain(client=Fake(), model="m").answer_law("q", [{"index": 1, "text": "x"}], "business")
    assert "business agent" in sent[0]
    GeminiBrain(client=Fake(), model="m").answer_law("q", [{"index": 1, "text": "x"}])
    assert "salaried person" in sent[1]


def test_the_freelancer_agents_sections_exist_in_the_law_library():
    import json
    corpus = main.ROOT / "training" / "retriever" / "data" / "corpus.jsonl"
    ids = {json.loads(line)["id"] for line in corpus.open(encoding="utf-8")}
    for agent in AGENTS.values():
        assert set(agent.pins) <= ids, agent.name


def test_warm_up_never_raises():
    class Broken:
        def embed_query(self, text):
            raise ConnectionError("database missing")
    DragLawSearch(retriever=Broken(), orchestrator=Orchestrator()).warm_up()     # only logged

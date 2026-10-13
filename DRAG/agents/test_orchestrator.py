"""Run: python test_orchestrator.py  (fake retriever + fake LLM: no Ollama or Chroma needed)"""
from base_agent import AgentError
from orchestrator import Orchestrator, detect_types
from schemas import ChatRequest, Profile, SalaryContext
from test_agents import FakeLLM, FakeRetriever, SeqLLM, chunk

try:
    from fastapi.testclient import TestClient
    from server import create_app
except ImportError:
    TestClient = None
    create_app = None


def orch(reply="See [1].", chunks=None, llm=None, **kw):
    r = FakeRetriever([chunk(1), chunk(2)] if chunks is None else chunks)
    l = llm or FakeLLM(reply)
    return Orchestrator(retriever=r, llm=l, **kw), r, l


def rq(q, types=("salaried",), sc=None, biz=0, other=0, entity=None):
    return ChatRequest(
        question=q,
        profile=Profile(filer_types=list(types), tax_year=2027, entity_type=entity),
        salary_context=sc, business_income_annual=biz, other_income_annual=other,
    )


# ---- routing ----------------------------------------------------------------
def test_detect_types():
    assert detect_types("my upwork freelance income") == ["freelancer"]
    assert detect_types("my salary and my shop") == ["salaried", "business"]
    assert detect_types("what is a tax credit?") == []


def test_route_uses_profile_when_question_is_generic():
    o, _, _ = orch()
    assert o.route(rq("What is a tax credit?", types=["salaried", "business"])) == (["salaried", "business"], [])


def test_route_question_overrides_profile():
    o, _, _ = orch()
    names, notes = o.route(rq("tax on my freelance income", types=["salaried"]))
    assert names == ["freelancer"] and notes


def test_route_defaults_to_salaried():
    o, _, _ = orch()
    names, notes = o.route(rq("What is a tax credit?", types=[]))
    assert names == ["salaried"] and notes


def test_route_caps_agents():
    o, _, _ = orch(max_agents=2)
    names, notes = o.route(rq("What is a tax credit?", types=["salaried", "business", "freelancer"]))
    assert len(names) == 2 and any("not consulted" in n for n in notes)


# ---- answering and merging --------------------------------------------------
def test_single_agent_passthrough():
    o, _, l = orch()
    resp = o.answer(rq("What is a tax credit?"))
    assert resp.agent_used == "salaried" and len(l.calls) == 1


def test_two_agents_with_different_answers_merge_and_renumber_citations():
    llm = SeqLLM(["Salary rule [1].", "Freelance rule [1]."])
    o, _, _ = orch(llm=llm)
    resp = o.answer(rq("What is a tax credit?", types=["salaried", "freelancer"]))
    assert resp.agent_used == "salaried+freelancer" and len(llm.calls) == 2
    assert "Salary income:" in resp.answer and "Freelance income:" in resp.answer
    assert "[1]" in resp.answer and "[2]" in resp.answer
    assert [c.index for c in resp.citations] == [1, 2]


def test_two_agents_with_identical_answers_show_it_once():
    o, _, l = orch(reply="Same answer [1].")
    resp = o.answer(rq("What is a tax credit?", types=["salaried", "freelancer"]))
    assert resp.agent_used == "salaried+freelancer"
    assert resp.answer == "Same answer [1]." and "Salary income:" not in resp.answer


def test_mixed_filer_calculation_shown_once_and_without_model():
    o, _, l = orch()
    resp = o.answer(rq("How much tax do I pay?", types=["salaried", "freelancer"], sc=SalaryContext(amount=200_000)))
    assert l.calls == []                                     # answered by code
    assert len(resp.calculations) == 1 and resp.calculations[0]["annual_tax"] == 156_000
    assert resp.agent_used == "salaried+freelancer" and "Salary income:" not in resp.answer


def test_freelancer_without_salary_uses_non_salaried_table():
    o, _, _ = orch()
    resp = o.answer(rq("How much tax do I owe?", types=["freelancer"], biz=1_000_000))
    c = resp.calculations[0]
    assert c["category"] == "non_salaried_aop" and c["annual_tax"] == 60_000


def test_freelancer_mixed_with_salary_follows_75_percent_rule():
    o, _, _ = orch()
    resp = o.answer(rq("How much tax do I owe?", types=["freelancer"],
                       sc=SalaryContext(amount=50_000), biz=1_000_000))   # salary 600k of 1.6M
    assert resp.calculations[0]["category"] == "non_salaried_aop"


def test_no_income_figures_gives_warning_not_a_guess():
    o, _, _ = orch()
    resp = o.answer(rq("How much tax do I owe?", types=["freelancer"]))
    assert resp.calculations == [] and any("No income figures" in w for w in resp.warnings)


def test_company_gets_no_calculation():
    o, _, _ = orch()
    resp = o.answer(rq("How much tax do I pay?", types=["business"], biz=5_000_000, entity="company"))
    assert resp.calculations == [] and any("company" in w for w in resp.warnings)


def test_business_entity_reaches_retriever():
    o, r, _ = orch()
    o.answer(rq("What is a tax credit?", types=["business"], entity="AOP"))
    assert r.queries[0][1]["entity_type"] == "AOP"


def test_one_agent_failing_degrades_gracefully():
    class Flaky:
        n = 0
        def __call__(self, messages):
            Flaky.n += 1
            if Flaky.n == 2:
                raise AgentError("ollama down")
            return "See [1]."
    o, _, _ = orch(llm=Flaky())
    resp = o.answer(rq("What is a tax credit?", types=["salaried", "freelancer"]))
    assert resp.agent_used == "salaried" and any("could not respond" in w for w in resp.warnings)


def test_all_agents_failing_raises():
    def boom(messages):
        raise AgentError("ollama down")
    o, _, _ = orch(llm=boom)
    try:
        o.answer(rq("What is a tax credit?"))
    except AgentError:
        return
    raise AssertionError("expected AgentError")


# ---- server -----------------------------------------------------------------
PAYLOAD = {"question": "How much tax do I pay?", "profile": {"filer_types": ["salaried"], "tax_year": 2027},
           "salary_context": {"amount": 200000, "basis": "gross", "period": "monthly"}}


def test_server_health_and_chat():
    if TestClient is None or create_app is None:
        return print("      (skipped: fastapi not installed)")
    o, _, _ = orch()
    with TestClient(create_app(orchestrator=o)) as c:
        assert c.get("/health").json()["status"] == "ok"
        body = c.post("/chat", json=PAYLOAD).json()
        assert set(body) == {"answer", "citations", "calculations", "warnings", "agent_used"}
        assert body["calculations"][0]["annual_tax"] == 156_000


def test_server_rejects_bad_input():
    if TestClient is None or create_app is None:
        return print("      (skipped: fastapi not installed)")
    o, _, _ = orch()
    with TestClient(create_app(orchestrator=o)) as c:
        assert c.post("/chat", json={**PAYLOAD, "question": ""}).status_code == 422
        assert c.post("/chat", json={**PAYLOAD, "business_income_annual": -5}).status_code == 422


def test_server_returns_503_when_llm_is_down():
    if TestClient is None or create_app is None:
        return print("      (skipped: fastapi not installed)")
    def boom(messages):
        raise AgentError("ollama down")
    o, _, _ = orch(llm=boom)
    with TestClient(create_app(orchestrator=o)) as c:
        # a law question needs the model; calculation questions no longer do
        assert c.post("/chat", json={**PAYLOAD, "question": "What is a tax credit?"}).status_code == 503
        assert c.post("/chat", json=PAYLOAD).status_code == 200


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for f in fns:
        f()
        print("ok  ", f.__name__)
    print(f"\n{len(fns)} tests passed")

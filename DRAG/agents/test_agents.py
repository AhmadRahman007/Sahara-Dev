"""Run: python test_agents.py   (uses a fake retriever and fake LLM, so no Ollama or Chroma needed)"""
from datetime import date
from types import SimpleNamespace as NS

from base_agent import NO_INFO_ANSWER, NO_SUPPORT_ANSWER, current_tax_year
from salaried_agent import SalariedAgent
from schemas import ChatRequest, Profile, SalaryContext, Turn


def chunk(i, text="Some law text.", ver=False, source="Finance Act 2026", section="5(44)(a)"):
    return NS(chunk_id=f"c{i}", text=text, needs_verification=ver,
              metadata={"source_document": source, "section_id": section, "page_range": "10-11"})


class FakeRetriever:
    def __init__(self, chunks):
        self.chunks, self.queries = chunks, []

    def retrieve(self, query, **kw):
        self.queries.append((query, kw))
        return NS(chunks=self.chunks, filter_relaxed=False, missing_pins=[])


class FakeLLM:
    def __init__(self, reply="Tax is Rs. 156,000 [1]."):
        self.reply, self.calls = reply, []

    def __call__(self, messages):
        self.calls.append(messages)
        return self.reply


class SeqLLM:
    """Returns the given replies in order (the last one repeats)."""
    def __init__(self, replies):
        self.replies, self.calls = replies, []

    def __call__(self, messages):
        self.calls.append(messages)
        return self.replies[min(len(self.calls) - 1, len(self.replies) - 1)]


def agent(chunks=None, reply="Tax is Rs. 156,000 [1].", llm=None):
    r = FakeRetriever([chunk(1), chunk(2)] if chunks is None else chunks)
    l = llm or FakeLLM(reply)
    return SalariedAgent(retriever=r, llm=l), r, l


def req(q="How much tax do I pay on my salary?", sc: SalaryContext | None = SalaryContext(amount=200_000), **kw):
    return ChatRequest(question=q, profile=Profile(tax_year=2027), salary_context=sc, **kw)


# ---- path A: calculation answered by code ------------------------------------
def test_calculation_question_is_answered_by_code_without_model_or_retrieval():
    a, r, l = agent()
    resp = a.answer(req())
    assert l.calls == [] and r.queries == []
    assert "156,000" in resp.answer and "[1]" in resp.answer
    assert resp.calculations[0]["annual_tax"] == 156_000
    assert resp.citations[0].chunk_id == "finance_act:5(44)(a):66"
    assert any("Annualised" in w for w in resp.warnings)
    assert any("tax year 2027" in w for w in resp.warnings)        # assumption surfaced


def test_working_is_in_calculations_not_free_text():
    a, _, _ = agent()
    resp = a.answer(req())
    steps = resp.calculations[0]["steps"]
    assert any("116,000" in s and "20%" in s and "156,000" in s for s in steps)


def test_net_salary_is_refused_with_warning():
    a, _, _ = agent()
    resp = a.answer(req(sc=SalaryContext(amount=180_000, basis="net")))
    assert resp.calculations == []
    assert any("gross" in w for w in resp.warnings)


def test_mixed_income_uses_non_salaried_table():
    a, _, _ = agent()
    resp = a.answer(req(sc=SalaryContext(amount=50_000), other_income_annual=1_000_000))
    assert resp.calculations[0]["category"] == "non_salaried_aop"   # salary 600k of 1.6M


# ---- path B: model explains the law ------------------------------------------
def test_explain_question_with_calculation_goes_through_model():
    a, r, l = agent()
    resp = a.answer(req(q="Why is my tax so high? Explain the slab."))
    assert len(l.calls) == 1 and len(r.queries) == 1
    prompt = l.calls[0][-1]["content"]
    assert "156,000" in prompt and "VERIFIED CALCULATIONS" in prompt
    assert "shown to the user separately" in prompt
    assert resp.calculations[0]["annual_tax"] == 156_000


def test_no_calculation_for_non_calculation_question():
    a, _, _ = agent()
    resp = a.answer(req(q="What is a tax credit?"))
    assert resp.calculations == []


def test_nothing_found_skips_llm():
    a, _, l = agent(chunks=[])
    resp = a.answer(req(q="What is a tax credit?"))
    assert resp.answer == NO_INFO_ANSWER and l.calls == []


def test_citations_parsed_and_invalid_ignored():
    a, _, _ = agent(reply="First [2], then [1], also [9] and [2] again.")
    resp = a.answer(req(q="What is a tax credit?"))
    assert [c.index for c in resp.citations] == [2, 1]
    assert resp.citations[0].chunk_id == "c2"
    assert "[9]" not in resp.answer


def test_uncited_answer_is_retried_then_withheld():
    a, _, l = agent(reply="No, the law gives no such credit.")
    resp = a.answer(req(q="What is a tax credit?"))
    assert len(l.calls) == 2                                          # original + one retry
    assert resp.answer == NO_SUPPORT_ANSWER
    assert resp.citations and all(c.cited is False for c in resp.citations)
    assert any("withheld" in w for w in resp.warnings)


def test_uncited_first_attempt_recovers_on_retry():
    a, _, l = agent(llm=SeqLLM(["No citation here.", "A credit exists [1]."]))
    resp = a.answer(req(q="What is a tax credit?"))
    assert len(l.calls) == 2 and resp.answer == "A credit exists [1]."
    assert resp.citations[0].cited is True


def test_needs_verification_warning():
    a, _, _ = agent(chunks=[chunk(1, ver=True, source="Withholding Tax Card TY2026")])
    resp = a.answer(req(q="What is a tax credit?"))
    assert any("needing verification" in w for w in resp.warnings)


def test_history_is_included_and_trimmed():
    a, _, l = agent()
    hist = [Turn(role="user" if i % 2 == 0 else "assistant", content=f"t{i}") for i in range(10)]
    a.answer(ChatRequest(question="What is a tax credit?", history=hist))
    msgs = l.calls[0]
    assert msgs[0]["role"] == "system" and len(msgs) == 1 + 4 + 1


def test_query_expansion_applied_only_when_relevant():
    a, r, _ = agent()
    a.answer(req(q="What is the slab for me?", sc=None))
    a.answer(req(q="Tell me about filing deadlines", sc=None))
    assert "600,000" in r.queries[0][0]
    assert r.queries[1][0] == "Tell me about filing deadlines"
    assert r.queries[0][1]["income_types"] == ["has_salary_income"]
    assert r.queries[0][1]["question"] == "What is the slab for me?"       # user's words, not the expansion


def test_donation_expansion():
    a, r, _ = agent()
    a.answer(req(q="Do I get a tax credit for donations?", sc=None))
    assert "charitable donations" in r.queries[0][0]


def test_context_and_citation_use_the_repaired_section():
    c = NS(chunk_id="x", text="A person shall be entitled to a tax credit.", needs_verification=False,
           metadata={"source_document": "Income Tax Ordinance 2001", "section_id": "(1)",
                     "resolved_section": "61", "resolved_title": "Charitable donations", "resolved_page": 120})
    a, _, l = agent(chunks=[c], reply="A credit exists [1].")
    resp = a.answer(req(q="What is a tax credit?"))
    prompt = l.calls[0][-1]["content"]
    assert "section 61 (Charitable donations)" in prompt and "page 120" in prompt
    cit = resp.citations[0]
    assert cit.section_id == "61" and cit.section_title == "Charitable donations" and cit.page_range == "120"


def test_subsection_only_label_is_not_shown_as_a_section():
    c = NS(chunk_id="x", text="Some text.", needs_verification=False,
           metadata={"source_document": "Income Tax Ordinance 2001", "section_id": "(1)"})
    a, _, l = agent(chunks=[c], reply="See [1].")
    resp = a.answer(req(q="What is a tax credit?"))
    assert "section (1)" not in l.calls[0][-1]["content"] and resp.citations[0].section_id is None


def test_current_tax_year():
    assert current_tax_year(date(2026, 10, 4)) == 2027
    assert current_tax_year(date(2026, 6, 30)) == 2026
    assert current_tax_year(date(2026, 7, 1)) == 2027


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for f in fns:
        f()
        print("ok  ", f.__name__)
    print(f"\n{len(fns)} tests passed")


def test_without_a_model_returns_closest_sections():
    from base_agent import NO_MODEL_ANSWER
    a = SalariedAgent(retriever=FakeRetriever([chunk(1), chunk(2)]), llm=None)
    resp = a.answer(req(q="What is a tax credit?"))
    assert resp.answer == NO_MODEL_ANSWER
    assert resp.citations and all(c.cited is False for c in resp.citations)


# --- Gemini as the agents' model (fake client: no key or network needed) ----------------------
def test_gemini_llm_converts_messages_and_redacts():
    from gemini_llm import make_gemini_llm

    class Reply:
        text = "Donations to approved bodies give a tax credit [1]."

    class Fake:
        def __init__(self):
            self.models, self.calls = self, []

        def generate_content(self, model, contents, config):
            self.calls.append((model, contents, config))
            return Reply()

    fake = Fake()
    llm = make_gemini_llm(client=fake, model="test-model")
    assert llm is not None
    out = llm([{"role": "system", "content": "Rules"}, {"role": "user", "content": "CNIC 35202-1234567-1, donations?"},
               {"role": "assistant", "content": "draft"}, {"role": "user", "content": "cite it"}])
    assert out.startswith("Donations")
    model, contents, config = fake.calls[0]
    assert model == "test-model" and config.system_instruction == "Rules"
    assert [c["role"] for c in contents] == ["user", "model", "user"]
    assert "35202" not in contents[0]["parts"][0]["text"]


def test_no_gemini_key_means_no_model(monkeypatch):
    import gemini_llm
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(gemini_llm, "_key_from_backend_env", lambda: None)
    assert gemini_llm.make_gemini_llm() is None

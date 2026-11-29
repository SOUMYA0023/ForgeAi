from app.factory import judge
from app.factory.judge import citation_check, refusal_check
from app.llm import fake
from app.runtime.definition import AgentResponse, Citation


def test_refusal_flag_text_agreement():
    assert refusal_check(AgentResponse(answer="I cannot answer that; it is not covered in my documents.", refused=True))["agree"]
    assert not refusal_check(AgentResponse(answer="I cannot answer that.", refused=False))["agree"]


def test_citation_check_flags_non_retrieved():
    r = AgentResponse(answer="x", citations=[Citation(document="D", chunk_id="c9")])
    out = citation_check(r, {"c1"}, {"d1"}, {"c1": "d1"}, [])
    assert out["not_retrieved"] == ["c9"]


async def test_llm_fact_check_rejects_fabricated_quote(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    from app.core.config import get_settings

    get_settings.cache_clear()
    fake.reset()
    fake.set_responder("judge/fact_check", {"present": "yes", "quote": "the limit is 25 days"})
    out = await judge.llm_fact_check("Annual leave is 25 days", "You receive generous holidays.")
    assert out["status"] == "unverified" and not out["quote_verified"]
    fake.set_responder("judge/fact_check", {"present": "yes", "quote": "25 days of leave"})
    out = await judge.llm_fact_check("Annual leave is 25 days", "You receive 25 days of leave a year.")
    assert out["status"] == "present"
    get_settings.cache_clear()


async def test_calibration_controls(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    from app.core.config import get_settings

    get_settings.cache_clear()
    fake.reset()

    def honest(_name, messages):
        ans = messages[-1]["content"].split('ANSWER:\n"""\n')[1].split('"""')[0]
        if "25 days" in ans:
            return '{"present": "yes", "quote": "25 days"}'
        return '{"present": "no", "quote": ""}'

    fake.set_responder("judge/fact_check", honest)
    case = {"case_id": "C01", "key_facts": ["Leave is 25 days"], "supporting_quote": "", "supporting_quotes": [{"quote": "Full-time staff get 25 days of leave."}]}
    cal = await judge.calibrate(case)
    assert cal["passed"], cal
    fake.set_responder("judge/fact_check", '{"present": "yes", "quote": "leave"}')  # a judge that says yes to everything
    cal = await judge.calibrate(case)
    assert cal["low_confidence"]
    get_settings.cache_clear()


async def test_empty_judge_output_never_counts_as_unsupported(monkeypatch):
    """A judge that returns nothing must not move topics to refusal (regression from a real free-tier run)."""
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    from app.core.config import get_settings

    get_settings.cache_clear()
    fake.reset()
    fake.set_responder("groundability/coverage", "")
    from app.factory import groundability

    async def no_search(*a, **k):
        from app.retrieval.search import RetrievedChunk

        return [RetrievedChunk("c1", "d1", "Doc", "doc.md", None, None, None, None, "Temporary passwords are valid for 24 hours.", 0.8, 0.1, 0.03)]

    monkeypatch.setattr(groundability, "hybrid_search", no_search)

    class S:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr(groundability, "session_scope", lambda: S())
    async def fake_embed(texts):
        return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(groundability, "embed", fake_embed)
    r = await groundability.assess_topic(None, "temporary password validity", ["d1"], "h")
    # strong retrieval (0.8) keeps the topic answerable even though the judge said nothing
    assert r["verdict"] == "partial" and r["model_verdict"] == "unusable"
    req = {"must_answer": [{"id": "MA-1", "topic": "x"}], "must_refuse": [], "capabilities": [], "acknowledge_gaps": [], "conflict_rules": [], "risks": []}
    final, _ = groundability.apply_consequences(req, [{**r, "id": "MA-1", "topic": "x"}], [], [], [], [])
    assert final["must_answer"] and not final["must_refuse"]

    # weak retrieval and no quote: only then is a topic unsupported
    async def weak(*a, **k):
        from app.retrieval.search import RetrievedChunk

        return [RetrievedChunk("c1", "d1", "Doc", "doc.md", None, None, None, None, "Office opening hours are 8 to 5.", 0.41, 0.0, 0.01)]

    monkeypatch.setattr(groundability, "hybrid_search", weak)
    fake.set_responder("groundability/coverage", {"source": None, "quote": "NONE", "verdict": "unsupported"})
    r2 = await groundability.assess_topic(None, "salary bands per grade", ["d1"], "h")
    assert r2["verdict"] == "unsupported"
    get_settings.cache_clear()


async def test_short_answer_uses_question_context_but_numbers_must_be_in_answer():
    q = "How quickly do Severity 1 incidents receive a response?"
    f = "Severity 1 incidents receive a response within 15 minutes"
    ok = await judge.check_fact(f, "within 15 minutes", low_confidence=True, question=q)
    assert ok["status"] == "present"
    bad = await judge.check_fact(f, "within 30 minutes", low_confidence=True, question=q)
    assert bad["status"] == "absent"
    echo = await judge.check_fact(f, "They get a response.", low_confidence=True, question=q)
    assert echo["status"] != "present"


async def test_calibration_perturbs_a_number_followed_by_a_period(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    from app.core.config import get_settings

    get_settings.cache_clear()
    fake.reset()
    seen = []

    def record(_n, messages):
        ans = messages[-1]["content"].split('ANSWER:\n"""\n')[1].split('"""')[0]
        seen.append(ans)
        return '{"present": "no", "quote": ""}'

    fake.set_responder("judge/fact_check", record)
    for fact, original in (("Unit price of the fuel injector is 1803.96", "1803.96"), ("Orders below USD 5,000 are approved by the superintendent", "5,000")):
        seen.clear()
        await judge.calibrate({"case_id": "C01", "key_facts": [fact], "supporting_quotes": [{"quote": fact}]})
        assert original not in seen[1], seen[1]  # the perturbed control really changes the number
    get_settings.cache_clear()

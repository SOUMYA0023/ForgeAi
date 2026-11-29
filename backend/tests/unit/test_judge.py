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

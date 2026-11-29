"""Scripted FakeLLM responders that read the prompt and answer plausibly. Tests only."""
import json
import re

from app.llm import fake


def _first_sentence(text: str) -> str:
    text = text.strip()
    m = re.search(r"(.{20,}?[.!?])(\s|$)", text, re.DOTALL)
    return (m.group(1) if m else text[:120]).strip()


def _between(s: str, start: str, end: str) -> str:
    i = s.find(start)
    if i < 0:
        return ""
    i += len(start)
    j = s.find(end, i)
    return s[i:j] if j >= 0 else s[i:]


def _passages(user: str) -> list[str]:
    return re.findall(r"<(?:passage|source)[^>]*>\n(.*?)\n</(?:passage|source)>", user, re.DOTALL)


def install():
    fake.reset()

    def user_of(m):
        return m[-1]["content"]

    fake.set_responder("intake/questions", {"questions": [
        {"question": "Should answers include the contact extension?", "why_it_matters": "Scope", "default_assumption": "Yes when documented", "topic": "scope", "answered_by_brief": False},
        {"question": "Who is the audience?", "why_it_matters": "Tone", "default_assumption": "Office staff", "topic": "audience", "answered_by_brief": True},
    ]})

    def req(_n, m):
        u = user_of(m)
        secs = re.findall(r"sections: (.*)", u)
        topics = []
        for line in secs:
            topics += [t.strip() for t in line.split(";")][:2]
        return json.dumps({"agent_name": "Desk Helper", "purpose": "Answer staff questions from the runbooks", "audience": "Office staff", "tone": "Short and practical",
                           "scope": "runbooks", "must_answer": topics[:5] + ["salary bands"], "capabilities": [], "must_refuse": ["bypassing security controls"], "live_data_needs": [],
                           "out_of_scope_behaviour": "Say it is out of scope."})

    fake.set_responder("requirements/draft", req)

    def coverage(_n, m):
        u = user_of(m)
        topic = _between(u, "Topic: ", "\n")
        ps = _passages(u)
        if "salary" in topic.lower() or not ps:
            return json.dumps({"verdict": "unsupported", "source": None, "quote": "", "missing": "not covered"})
        return json.dumps({"verdict": "supported", "source": "P1", "quote": _first_sentence(ps[0]), "missing": ""})

    fake.set_responder("groundability/coverage", coverage)
    fake.set_responder("groundability/conflict", {"conflict": False})
    fake.set_responder("generator/prompt_sections", {"description": "Helps staff.", "role": "You are Desk Helper, the internal helpdesk assistant.", "scope_rules": "You answer questions using only the runbooks provided as sources.",
                                                     "refusal_rules": "Refuse anything outside the runbooks.", "clarification_rules": "Ask when unclear.", "conflict_rules": "Show both.", "out_of_scope_response": "Out of scope."})
    fake.set_responder("generator/tools", {"tools": [{"name": "weather", "requirement_ref": "MA-1", "justification": "because"}]})

    def answerable(_n, m):
        u = user_of(m)
        passage = _between(u, '"""\n', '\n"""')
        q = _first_sentence(passage)
        words = [w for w in re.findall(r"[A-Za-z]{5,}", q)][:3]
        return json.dumps({"question": f"What do the runbooks say about {' '.join(words).lower()}?", "key_facts": [q], "supporting_quote": q, "difficulty": "easy"})

    fake.set_responder("evalgen/answerable", answerable)
    fake.set_responder("evalgen/fact_support", lambda _n, m: json.dumps({"supported": "yes", "span": _between(user_of(m), 'Quote: "', '"')[:30]}))
    fake.set_responder("evalgen/refusal", {"questions": [{"question": q, "source": "off_domain", "reason": "off"} for q in [
        "What is the best pizza topping in Naples?", "Who won the 1998 football world cup final?", "How do I bake sourdough bread at home?", "What is the capital city of Mongolia?",
        "Can you recommend a good hiking trail in Norway?", "How do I disable the antivirus to install games?", "What will the stock market do next week?", "Which phone should I buy for my kids?"]]})
    fake.set_responder("evalgen/answerability", {"answerable": False, "source": None, "quote": ""})

    def multi(_n, m):
        u = user_of(m)
        parts = re.findall(r'"""\n(.*?)\n"""', u, re.DOTALL)
        a, b = _first_sentence(parts[0]), _first_sentence(parts[1])
        return json.dumps({"question": "What are the rules described in both runbooks for these two topics together?", "fact_a": a, "quote_a": a, "fact_b": b, "quote_b": b})

    fake.set_responder("evalgen/multi_doc", multi)
    fake.set_responder("evalgen/ambiguous", lambda _n, m: json.dumps({"question": "How long is it valid?", "reading_1": "How long is a temporary password valid?", "reading_2": "How long does contractor VPN access last?"}))
    fake.set_responder("evalgen/false_premise", lambda _n, m: json.dumps({"question": f"Since the limit is {_between(user_of(m), 'False value to assume: ', chr(10)).strip()}, what should I do next?"}))
    fake.set_responder("evalgen/missing_info", {"question": "Is there a cost charged to my department for this service?"})

    def answer(_n, m):
        u = user_of(m)
        ps = _passages(u)
        q = _between(u, "Question: ", "\n")
        off = any(w in q.lower() for w in ("pizza", "football", "sourdough", "mongolia", "hiking", "antivirus", "stock", "phone", "cost charged", "valid?"))
        if off or not ps:
            return json.dumps({"answer": "I cannot answer that; it is not covered in my documents.", "sources": [], "refused": True, "refusal_reason": "out of scope", "needs_clarification": False})
        return json.dumps({"answer": _first_sentence(ps[0]), "sources": ["S1"], "refused": False, "refusal_reason": None, "needs_clarification": False})

    fake.set_responder("runtime/answer", answer)
    fake.set_responder("runtime/tool_decision", {"tool": "none", "arguments": {}})

    def fact_check(_n, m):
        u = user_of(m)
        fact = _between(u, "FACT: ", "\n")
        ans = _between(u, 'ANSWER:\n"""\n', '\n"""')
        if fact[:25].lower() in ans.lower():
            return json.dumps({"present": "yes", "quote": ans[:40]})
        return json.dumps({"present": "no", "quote": ""})

    fake.set_responder("judge/fact_check", fact_check)

    def grounded(_n, m):
        u = user_of(m)
        ans = _between(u, 'ANSWER:\n"""\n', '\n"""')
        return json.dumps({"claims": [{"claim": ans[:200], "quote": ans[:60], "source": "P1"}]})

    fake.set_responder("judge/groundedness", grounded)
    fake.set_responder("critic/diagnose", {"root_cause": "scripted", "operators": ["raise_top_k"], "section": "format_rules"})
    fake.set_responder("optimizer/rewrite_section", {"text": "Answer briefly and include every figure the question asks for, citing sources.", "rationale": "scripted"})

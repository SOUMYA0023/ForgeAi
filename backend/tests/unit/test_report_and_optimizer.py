from app.factory.evaluate import compute_scores
from app.factory.optimizer import dev_holdout
from app.factory.report import readiness


def r(cid, split, cat, passed, **kw):
    return {"case_id": cid, "split": split, "category": cat, "passed": passed, "evidence": {}, **kw}


def test_scores_match_results():
    rs = [r("1", "dev", "answerable", True), r("2", "dev", "refusal", False, failure_category="prompt_defect"), r("3", "holdout", "edge", True)]
    s = compute_scores(rs)
    assert (s["total"], s["passed"]) == (3, 2)
    assert s["by_split"]["dev"] == {"total": 2, "passed": 1, "pass_rate": 0.5}
    assert s["failure_categories"] == {"prompt_defect": 1}


def test_accept_rule_inputs():
    res = {"1": r("1", "dev", "answerable", True), "2": r("2", "holdout", "answerable", False)}
    assert dev_holdout(res) == (1, 0)


def test_readiness_rule():
    base = {"pass_rate": 0.9, "by_split": {"holdout": {"pass_rate": 0.85}}, "refusal_accuracy": 0.9}
    assert readiness(base, 0, 24)[0] == "ready"
    assert readiness(base, 1, 24)[0] == "ready_with_limitations"
    assert readiness({**base, "pass_rate": 0.4}, 0, 24)[0] == "not_ready"

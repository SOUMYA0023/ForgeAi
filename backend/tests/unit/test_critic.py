import pytest

from app.factory.critic import classify


def res(passed=False, refused=False, expected=("c1",), retrieved=("c1",), unsupported=False, contract=True):
    return {
        "passed": passed,
        "response": {"refused": refused, "answer": "x"},
        "evidence": {
            "expected_chunk_ids": list(expected),
            "retrieval": {"retrieved": list(retrieved)},
            "has_unsupported_claims": unsupported,
            "refusal": {"effective_refusal": refused},
            "contract": {"valid": contract},
        },
    }


@pytest.mark.parametrize(
    "behavior,result,expected",
    [
        ("answer", res(retrieved=("zz",)), "retrieval_miss"),
        ("answer", res(refused=True), "wrong_refusal"),
        ("answer", res(unsupported=True), "hallucination"),
        ("refuse", res(expected=(), unsupported=True), "hallucination"),
        ("refuse", res(expected=()), "prompt_defect"),
        ("answer", res(), "prompt_defect"),
        ("clarify", res(expected=()), "prompt_defect"),
        ("answer", res(passed=True), None),
    ],
)
def test_decision_tree(behavior, result, expected):
    assert classify({"expected_behavior": behavior}, result) == expected

import pytest
from pydantic import BaseModel

from app.llm.structured import extract_json


class M(BaseModel):
    a: int


@pytest.mark.parametrize(
    "text,expected",
    [
        ('{"a": 1}', {"a": 1}),
        ('Sure! Here it is:\n```json\n{"a": 2,}\n```', {"a": 2}),
        ('prefix {"a": 3, "b": "x}y"} suffix', {"a": 3, "b": "x}y"}),
        ('[{"a": 4}]', {"a": 4}),
    ],
)
def test_extract_json(text, expected):
    assert extract_json(text) == expected


def test_extract_json_failure():
    with pytest.raises(ValueError):
        extract_json("no json here")

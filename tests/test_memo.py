from investigator import memo

GOOD = {"cause": "promotion", "confidence": "medium", "summary": "s", "cannot_tell": "c", "next_step": "n",
        "evidence": [{"claim": "a", "sql": "SELECT 1", "value": 1}, {"claim": "b", "sql": "SELECT 2.5", "value": 2.5}]}


def test_a_complete_memo_passes():
    assert memo.problems(GOOD) == []
    assert memo.problems({k: v for k, v in GOOD.items() if k != "evidence"}, with_evidence=False) == []


def test_each_gap_is_named():
    def said(**changes):
        return " ".join(memo.problems(dict(GOOD, **changes)))

    assert "cause must be one of" in said(cause="aliens")
    assert "confidence" in said(confidence="very")
    assert "summary is missing" in said(summary="  ")
    assert "2 to 6 items" in said(evidence=GOOD["evidence"][:1])
    assert "value must be a number" in said(evidence=[GOOD["evidence"][0], {"claim": "b", "sql": "SELECT 2", "value": "2"}])
    assert "value must be a number" in said(evidence=[GOOD["evidence"][0], {"claim": "b", "sql": "SELECT 2", "value": True}])
    assert "Only SELECT statements" in said(evidence=[GOOD["evidence"][0], {"claim": "b", "sql": "DROP TABLE events", "value": 1}])
    assert "claim is missing" in said(evidence=[GOOD["evidence"][0], {"sql": "SELECT 2", "value": 2}])
    assert memo.problems("not a memo") == ["The memo must be an object."]


def test_the_tool_asks_for_evidence_only_when_there_are_tools():
    with_tools = memo.tool_schema(with_evidence=True)["input_schema"]
    without = memo.tool_schema(with_evidence=False)["input_schema"]
    assert "evidence" in with_tools["required"] and "evidence" not in without["properties"]
    assert with_tools["properties"]["cause"]["enum"] == list(memo.CAUSES) and len(memo.CAUSES) == 10
    assert set(memo.NO_FAULT) <= set(memo.CAUSES)

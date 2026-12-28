import pytest

from evals import rounds


def record(case, truth, said, commit="aaaaaaa1", ok=True):
    return {"case_id": case, "truth": truth, "right": said == truth, "commit": commit,
            "memo": {"cause": said} if said else None, "review": {"numbers_ok": ok} if said else None}


def test_two_runs_next_to_each_other():
    first = {"c1": record("c1", "promotion", "promotion"), "c2": record("c2", "broad_change", "promotion"),
             "c3": record("c3", "bot_traffic", "bot_traffic", ok=False)}
    second = {"c1": record("c1", "promotion", None), "c2": record("c2", "broad_change", "broad_change"),
              "c3": record("c3", "bot_traffic", "bot_traffic")}
    out = rounds.compare({"one": first, "two": second})
    assert [(r["right"], r["false_blame"], r["no_fault_cases"], r["numbers_confirmed"]) for r in out["runs"]] == [(2, 1, 1, 2), (2, 0, 1, 2)]
    assert [(w["case"], w["said"]) for w in out["ever_wrong"]] == [
        ("c1", {"one": "right", "two": "no memo"}), ("c2", {"one": "promotion", "two": "right"})]
    assert out["changed"] == [{"runs": ["one", "two"], "same_commit": True, "cases": ["c1", "c2"]}]
    text = rounds.to_markdown(out)
    assert "| one | `aaaaaaa` | 2 of 3 | 1 of 1 | 2 of 3 |" in text and "| one, two | yes | 2 |" in text


def test_runs_over_other_cases_are_refused():
    with pytest.raises(SystemExit, match="same cases"):
        rounds.compare({"one": {"c1": record("c1", "promotion", "promotion")}, "two": {"c2": record("c2", "promotion", "promotion")}})

"""The bench runner and the scoring, on three small cases with a stand-in for the model."""
import asyncio
import json
import os

import pytest

from evals import run_bench, score, show
from investigator import model
from investigator.model import tool_use
from worlds.shop import world

WEEK = "2015-06-29"
HEAVY = ("SELECT COUNT(*) FROM (SELECT visitor_id FROM events WHERE event = 'view' AND ts >= DATE '2015-06-29' "
         "GROUP BY visitor_id HAVING COUNT(*) >= 1000)")
EVENTS = "SELECT COUNT(*) FROM events"
PLAN = [
    ("bot_traffic", "bot_traffic", "planted", dict(bots=5, views_each=3000, step_s=3)),
    ("tracking_outage", "tracking_outage", "planted", dict(first_hour=40, hours=36)),
    ("broad_drop", "broad_change", "control", dict(share=0.22)),
]


@pytest.fixture(scope="module")
def cases(base, tmp_path_factory):
    folder = tmp_path_factory.mktemp("bench")
    out = []
    for number, (fault, cause, kind, params) in enumerate(PLAN, start=1):
        case = dict(id=f"t{number:03d}", kind=kind, cause=cause, week=WEEK, fault=fault, params=params, split="tune")
        alerts = world.build_case(base, str(folder / "tmp.duckdb"), WEEK, fault, params, seed=case["id"])
        case["alert"], case["other_alerts"] = alerts[0], [a["metric"] for a in alerts[1:]]
        out.append(case)
    return out


class FakeModel:
    """Without tools it always says broad_change. With tools it counts heavy visitors and decides from that.

    As Sonnet it reports one number wrongly, so that the reviewer has something to catch.
    """

    def __init__(self):
        self.calls = 0

    def __call__(self, model_name, system, messages, tools, max_tokens=8000):
        self.calls += 1
        usage = {"input_tokens": 2000, "output_tokens": 200}
        memo = {"confidence": "medium", "summary": "s", "cannot_tell": "c", "next_step": "n"}
        if len(tools) == 1:
            content = [tool_use("submit_memo", dict(memo, cause="broad_change"))]
        elif isinstance(messages[-1]["content"], str):
            content = [tool_use("run_query", {"sql": HEAVY}, "q1"), tool_use("run_query", {"sql": EVENTS}, "q2")]
        else:
            heavy, events = (json.loads(block["content"].split("\n(queries")[0])["rows"][0][0] for block in messages[-1]["content"])
            if model_name == model.SONNET:
                events = round(events * 1.05)     # five percent off, more than the reviewer lets pass
            evidence = [{"claim": "Visitors with at least 1,000 views.", "sql": HEAVY, "value": heavy},
                        {"claim": "Events in the log.", "sql": EVENTS, "value": events}]
            content = [tool_use("submit_memo", dict(memo, cause="bot_traffic" if heavy else "tracking_outage", evidence=evidence))]
        return {"content": content, "stop_reason": "tool_use", "usage": usage}


def test_run_score_and_resume(base, cases, tmp_path):
    out, fake, lines = str(tmp_path / "out"), FakeModel(), []
    args = (base, out, "tune", fake, cases, ["no_tools", "tools", "tools_runbook"], ["haiku", "sonnet"], 1.0)
    assert asyncio.run(run_bench.run(*args, say=lines.append)) is None
    records = score.load(os.path.join(out, "tune", "records"))
    assert len(records) == 18 and len(lines) == 18 and fake.calls == 6 + 12 * 2
    assert not any(name.endswith(".duckdb") for name in os.listdir(os.path.join(out, "cache")))

    summary = score.summarise(records, cases)
    rows = {(r["system"], r["model"]): r for r in summary["configs"]}
    assert [(r["system"], r["model"]) for r in summary["configs"]][0] == ("no_tools", "haiku")
    assert rows[("no_tools", "haiku")]["right"] == 1 and rows[("no_tools", "haiku")]["false_blame"] == 0
    assert rows[("no_tools", "haiku")]["memos_with_evidence"] == 0
    assert rows[("tools", "haiku")]["right"] == 2 and rows[("tools", "haiku")]["false_blame"] == 1
    assert rows[("tools", "haiku")]["memos_all_numbers_confirmed"] == 3 and rows[("tools", "haiku")]["mean_queries"] == 2
    assert rows[("tools", "sonnet")]["memos_all_numbers_confirmed"] == 0 and rows[("tools", "sonnet")]["evidence_items_confirmed"] == 3
    assert rows[("tools", "sonnet")]["right_and_confirmed"] == 0 and rows[("tools", "haiku")]["right_and_confirmed"] == 2
    assert abs(rows[("tools", "haiku")]["mean_usd"] - 2 * (2000 * 0.10 + 200 * 0.50) / 1e6) < 1e-12
    pair = summary["pairs"][0]
    assert (pair["first"], pair["second"]) == (["tools", "haiku"], ["no_tools", "haiku"])
    assert (pair["only_first_right"], pair["only_second_right"], pair["p"]) == (2, 1, 1.0)
    assert summary["by_cause"]["broad_change"]["tools/haiku"] == [0, 1]
    assert summary["lookup_floor"] == {"right": 2, "n": 3}      # two cases share metric and direction, one answer each
    text = score.to_markdown(summary)
    assert "| tools | haiku | 2 of 3 (67%) |" in text and "exact McNemar" in text

    record = records[0]
    assert record["truth"] and record["steps"][0]["type"] == "ticket" and "signature" not in json.dumps(record)

    # the same records as text for a person
    wrong = next(r for r in records if r["system"] == "tools" and r["model_short"] == "haiku" and not r["right"])
    assert "WRONG" in show.line(wrong) and "is broad_change" in show.line(wrong) and "said tracking_outage" in show.line(wrong)
    text = show.transcript(wrong)
    assert "TICKET" in text and "RUN_QUERY: SELECT COUNT(*) FROM events" in text and "MEMO" in text and "evidence 2: confirmed" in text

    # a second start finds every record and calls nothing
    before = fake.calls
    assert asyncio.run(run_bench.run(*args, say=lines.append)) is None and fake.calls == before


def test_spending_limit_stops_the_run_and_keeps_what_is_done(base, cases, tmp_path):
    out, fake = str(tmp_path / "out"), FakeModel()
    reason = asyncio.run(run_bench.run(base, out, "tune", fake, cases, ["tools"], ["opus"], 0.02, parallel=1, say=lambda line: None))
    assert "spending limit" in reason
    saved = score.load(os.path.join(out, "tune", "records"))
    assert len(saved) == 1 and saved[0]["case_id"] == "t001"      # 0.012 per call: the first case fits, the second does not


def test_other_data_is_noticed(base, cases, tmp_path):
    changed = [dict(cases[0], alert=dict(cases[0]["alert"], value=cases[0]["alert"]["value"] * 1.01))]
    reason = asyncio.run(run_bench.run(base, str(tmp_path / "out"), "tune", FakeModel(), changed, ["tools"], ["haiku"], 1.0))
    assert "data file" in reason


def test_pilot_takes_one_case_of_each_kind():
    with open(os.path.join(run_bench.ROOT, "bench", "cases.json")) as f:
        real_cases = json.load(f)
    pilot = run_bench.pick_cases(real_cases, "pilot")
    assert [c["kind"] for c in pilot] == ["real", "planted", "control"] and all(c["split"] == "tune" for c in pilot)
    assert len(run_bench.pick_cases(real_cases, "test")) == 31
    assert score.lookup_floor(real_cases, [c for c in real_cases if c["split"] == "test"]) == {"right": 17, "n": 31}

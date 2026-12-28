"""The loop, driven by a script in place of the model."""
import json

from investigator import agent, memo, model, review, server
from investigator.model import ScriptedModel, tool_use

HEAVY = ("SELECT COUNT(*) FROM (SELECT visitor_id FROM events WHERE event = 'view' AND ts >= DATE '2015-06-29' "
         "GROUP BY visitor_id HAVING COUNT(*) >= 1000)")
SHARE = ("SELECT ROUND(SUM(n) FILTER (WHERE n >= 1000) / SUM(n), 4) FROM (SELECT visitor_id, COUNT(*) AS n FROM events "
         "WHERE event = 'view' AND ts >= DATE '2015-06-29' GROUP BY visitor_id)")


def good_memo(heavy, share):
    return {"cause": "bot_traffic", "confidence": "high",
            "summary": "A few visitors made thousands of views each. Without them the week is normal.",
            "evidence": [{"claim": "Visitors with at least 1,000 views in the week.", "sql": HEAVY, "value": heavy},
                         {"claim": "Share of the week's views that came from them.", "sql": SHARE, "value": share}],
            "cannot_tell": "The log has no user agent, so it cannot say what kind of client this was.",
            "next_step": "Filter these visitors out of the metrics and block the client."}


def last_number(messages):
    """The single number in the newest tool result."""
    return json.loads(messages[-1]["content"][0]["content"].split("\n(queries")[0])["rows"][0][0]


def test_investigation_with_tools(bot_case):
    db, alerts = bot_case
    seen = {}

    def read_heavy(messages):
        seen["heavy"] = last_number(messages)
        return [tool_use("run_query", {"sql": SHARE})]

    def write_memo(messages):
        seen["share"] = last_number(messages)
        return [{"type": "text", "text": "Done."}, tool_use("submit_memo", good_memo(seen["heavy"], seen["share"]))]

    script = ScriptedModel([
        [tool_use("list_tables", {})],
        [tool_use("run_query", {"sql": HEAVY})],
        read_heavy,
        write_memo,
    ])
    budget = model.Budget(1.0)
    record = agent.run(script, model.HAIKU, "tools_runbook", db, alerts[0], "2015-06-29",
                       budget=budget, server_target=server.make_server(db))
    assert record["status"] == "memo" and record["memo"]["cause"] == "bot_traffic"
    assert record["queries"] == 2 and record["turns"] == 4 and seen["heavy"] == 5
    assert abs(record["usd"] - 4 * (1000 * 0.10 + 100 * 0.50) / 1e6) < 1e-9 and abs(budget.spent - record["usd"]) < 1e-9
    assert [s["type"] for s in record["steps"]] == ["ticket", "model", "tool", "model", "tool", "model", "tool", "model", "tool"]

    checked = review.review(record["memo"], db)
    assert checked["numbers_ok"] and [c["ok"] for c in checked["checks"]] == [True, True]
    text = memo.to_markdown(record["memo"], alerts[0], "2015-06-29", checked)
    assert "bot_traffic" in text and "(checked)" in text

    wrong = good_memo(seen["heavy"] + 3, seen["share"])
    checked = review.review(wrong, db)
    assert not checked["numbers_ok"] and "rerun gives 5" in checked["checks"][0]["note"]


def test_bad_memo_is_sent_back_and_queries_are_capped(bot_case):
    db, alerts = bot_case
    bad = {"cause": "gremlins", "confidence": "high", "summary": "x", "cannot_tell": "x", "next_step": "x", "evidence": []}
    script = ScriptedModel([
        [tool_use("run_query", {"sql": "SELECT 1"}, "a"), tool_use("run_query", {"sql": "SELECT 2"}, "b")],
        [tool_use("run_query", {"sql": "DROP TABLE events"})],
        [tool_use("submit_memo", bad)],
        [tool_use("submit_memo", good_memo(5, 0.5))],
    ])
    record = agent.run(script, model.HAIKU, "tools", db, alerts[0], "2015-06-29",
                       server_target=server.make_server(db), max_queries=2)
    tools = [s for s in record["steps"] if s["type"] == "tool"]
    assert [t["is_error"] for t in tools] == [False, False, True, True, False]
    assert "used all 2 queries" in tools[2]["output"] and "cause must be one of" in tools[3]["output"]
    assert record["status"] == "memo" and record["queries"] == 2


def test_model_that_never_hands_in_a_memo(bot_case):
    db, alerts = bot_case
    script = ScriptedModel([[{"type": "text", "text": "I think it is bots."}], [{"type": "text", "text": "As I said."}]])
    record = agent.run(script, model.HAIKU, "tools", db, alerts[0], "2015-06-29", server_target=server.make_server(db))
    assert record["status"] == "no_memo" and record["memo"] is None and record["turns"] == 2


def test_without_tools_the_model_gets_the_weekly_table(bot_case):
    db, alerts = bot_case
    short = {"cause": "bot_traffic", "confidence": "low", "summary": "Views per session jumped.",
             "cannot_tell": "Everything below the weekly level.", "next_step": "Query the events."}
    seen = {}

    def answer(messages):
        seen["ticket"] = messages[0]["content"]
        return [tool_use("submit_memo", short)]

    record = agent.run(ScriptedModel([answer]), model.HAIKU, "no_tools", db, alerts[0], "2015-06-29")
    assert record["status"] == "memo" and record["queries"] == 0
    assert "views_per_session" in seen["ticket"] and "2015-06-29 | " in seen["ticket"] and "cannot query" in agent.system_prompt("no_tools")
    assert "runbook" in agent.system_prompt("tools_runbook") and "runbook" not in agent.system_prompt("tools")


def test_budget_stops_the_run(bot_case):
    db, alerts = bot_case
    script = ScriptedModel([[tool_use("run_query", {"sql": "SELECT 1"})]] * 5)
    record = agent.run(script, model.OPUS, "tools", db, alerts[0], "2015-06-29",
                       budget=model.Budget(0.01), server_target=server.make_server(db))
    assert record["status"] == "budget" and record["turns"] == 2


def test_prices():
    usage = {"input_tokens": 1_000_000, "output_tokens": 100_000, "cache_creation_input_tokens": 200_000, "cache_read_input_tokens": 3_000_000}
    assert abs(model.dollars(model.SONNET, usage) - (2.00 + 1.00 + 0.50 + 0.30)) < 1e-9

"""The whole path on made-up data, with a script in place of the model.

    python -m investigator.demo

It needs no API key and no download. It writes a made-up event log, plants
bot traffic in one week and then runs the real pieces: the warehouse server as
its own process, the investigation loop, the reviewer and the approval queue.

Only the model's answers are scripted. The demo shows how the parts fit
together. It says nothing about how well a model investigates.
"""
import json
import os
import sys

from investigator import agent, memo, model, review
from investigator.model import ScriptedModel, tool_use
from investigator.queue import Queue
from worlds.shop import synthetic, world

WEEK = "2015-06-29"
IN_WEEK = f"ts >= DATE '{WEEK}' AND ts < DATE '{WEEK}' + 7"
HEAVY = f"SELECT COUNT(*) FROM (SELECT visitor_id FROM events WHERE event = 'view' AND {IN_WEEK} GROUP BY visitor_id HAVING COUNT(*) >= 1000)"
SHARE = ("SELECT ROUND(100.0 * SUM(n) FILTER (WHERE n >= 1000) / SUM(n), 1) FROM "
         f"(SELECT visitor_id, COUNT(*) AS n FROM events WHERE event = 'view' AND {IN_WEEK} GROUP BY visitor_id)")
REST = (f"WITH heavy AS (SELECT visitor_id FROM events WHERE event = 'view' AND {IN_WEEK} GROUP BY visitor_id HAVING COUNT(*) >= 1000) "
        f"SELECT ROUND(SUM(views) / COUNT(*), 3) FROM sessions WHERE started_at >= DATE '{WEEK}' AND started_at < DATE '{WEEK}' + 7 "
        "AND visitor_id NOT IN (SELECT visitor_id FROM heavy)")
HISTORY = "SELECT week, sessions, ROUND(views_per_session, 3) AS views_per_session FROM weekly_metrics WHERE complete ORDER BY week DESC LIMIT 5"


def number_in(messages):
    """The single number in the newest tool result."""
    text = messages[-1]["content"][0]["content"]
    return json.loads(text.split("\n(queries used")[0])["rows"][0][0]


def script():
    """The scripted investigation: look at the history, count heavy visitors, size them, check the rest."""
    found = {}

    def after_heavy(messages):
        found["heavy"] = number_in(messages)
        return [tool_use("run_query", {"sql": SHARE})]

    def after_share(messages):
        found["share"] = number_in(messages)
        return [tool_use("run_query", {"sql": REST})]

    def write_memo(messages):
        found["rest"] = number_in(messages)
        return [tool_use("submit_memo", {
            "cause": "bot_traffic", "confidence": "high",
            "summary": (f"{found['heavy']} visitors made at least 1,000 views each in the week and account for "
                        f"{found['share']}% of all views. Without them, views per session are {found['rest']}, in line with earlier weeks."),
            "evidence": [
                {"claim": "Visitors with at least 1,000 views in the alert week.", "sql": HEAVY, "value": found["heavy"]},
                {"claim": "Their share of the week's views, in percent.", "sql": SHARE, "value": found["share"]},
                {"claim": "Views per session in the alert week without these visitors.", "sql": REST, "value": found["rest"]},
            ],
            "cannot_tell": "The log has no user agent or IP address, so it cannot say what kind of client made the requests.",
            "next_step": "Leave these visitors out of the weekly metrics and ask the platform team to rate-limit the client.",
        })]

    return ScriptedModel([
        [tool_use("list_tables", {})],
        [tool_use("run_query", {"sql": HISTORY})],
        [tool_use("run_query", {"sql": HEAVY})],
        after_heavy, after_share, write_memo,
    ])


def main(folder="demo_out", say=print):
    os.makedirs(folder, exist_ok=True)
    log = os.path.join(folder, "events.parquet")
    db = os.path.join(folder, "case.duckdb")
    say("1. Writing a made-up event log and planting bot traffic in the week of " + WEEK)
    synthetic.write(log)
    alerts = world.build_case(log, db, WEEK, "bot_traffic", dict(bots=5, views_each=3000, step_s=3), seed="demo")
    say("   Alert: " + memo.alert_sentence(alerts[0], WEEK))
    say("2. Investigating. The warehouse server runs as its own process; the model's answers come from a script.")
    record = agent.run(script(), model.SCRIPTED, "tools_runbook", db, alerts[0], WEEK, [a["metric"] for a in alerts[1:]],
                       log_path=os.path.join(folder, "queries.jsonl"))
    for step in record["steps"]:
        if step["type"] == "tool":
            asked = step["input"].get("sql", "") if isinstance(step["input"], dict) else ""
            say(f"   {step['name']:12s} {asked[:90]}")
    say("3. Checking the memo: every evidence query is run again.")
    checked = review.review(record["memo"], db)
    for check in checked["checks"]:
        say(f"   evidence {check['number']}: " + (f"confirmed ({check['found']})" if check["ok"] else "NOT confirmed, " + check["note"]))
    queue_folder = os.path.join(folder, "queue")
    number = Queue(queue_folder).add(record, checked)
    say(f"4. Memo {number} waits for approval.")
    say("")
    say(memo.to_markdown(record["memo"], alerts[0], WEEK, checked))
    say(f"Open the approval page with:  python -m investigator.app --queue {queue_folder}")
    say("and go to http://127.0.0.1:8000")
    return record, checked, queue_folder


if __name__ == "__main__":
    main(*sys.argv[1:2])

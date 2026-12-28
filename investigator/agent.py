"""The investigator: a loop in which the model asks for queries and ends with a memo.

Three systems are built from the same loop, so that they can be compared:

    no_tools        the model sees the weekly table only and cannot query
    tools           the model can query the database through the MCP server
    tools_runbook   the same, plus the runbook in skills/alert-investigation/SKILL.md
"""
import asyncio
import json
import os
import sys
import time

from mcp import Client, StdioServerParameters

from investigator import memo as memo_rules
from investigator import model as model_api
from investigator import server

SYSTEMS = ("no_tools", "tools", "tools_runbook")
MAX_TURNS = 40        # model calls per investigation
MAX_QUERIES = 25      # run_query calls per investigation
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNBOOK = os.path.join(ROOT, "skills", "alert-investigation", "SKILL.md")


def runbook_text():
    """The body of the skill file, without its header block."""
    text = open(RUNBOOK).read()
    return text.split("---", 2)[2].strip() if text.startswith("---") else text


def system_prompt(system, max_queries=MAX_QUERIES):
    causes = "\n".join(f"- {name}: {meaning}" for name, meaning in memo_rules.CAUSES.items())
    parts = [
        "You investigate metric alerts for the data team of an online shop.\n"
        "An alert says that a weekly metric moved away from its usual level. Find out why, "
        "and write a short memo. A person reads the memo and decides what to do. You do not fix anything.",
        "The possible causes. Pick exactly one:\n" + causes,
    ]
    if system == "no_tools":
        parts.append("You cannot query the data. Decide from the table in the message, then call submit_memo once.")
    else:
        parts.append(
            "Rules:\n"
            "- Look at the data with the tools. They only read.\n"
            f"- You may run at most {max_queries} queries. Aggregate in SQL and keep results small.\n"
            "- Base every claim on a query result. If the data cannot tell, say so.\n"
            "- When you are done, call submit_memo once. Each evidence item needs one query that "
            "returns a single number, and that number."
        )
    if system == "tools_runbook":
        parts.append("The team's runbook for this task follows.\n\n" + runbook_text())
    return "\n\n".join(parts)


def weekly_table(db_path, week):
    """The last nine weeks of metrics and fired alerts as text, for the system without tools."""
    con = server.connect(db_path)
    try:
        rows = con.execute(
            "SELECT week, active_visitors, sessions, round(views_per_session, 3), round(cart_rate, 4), "
            "round(session_conversion, 4), orders, round(items_per_order, 3) FROM weekly_metrics "
            "WHERE complete AND week <= $w ORDER BY week DESC LIMIT 9", {"w": week}).fetchall()
        fired = con.execute(
            "SELECT week, metric, round(change * 100, 1) FROM alerts WHERE fired AND week <= $w ORDER BY week", {"w": week}).fetchall()
    finally:
        con.close()
    lines = ["week | active_visitors | sessions | views_per_session | cart_rate | session_conversion | orders | items_per_order"]
    lines += [" | ".join(str(cell) for cell in row) for row in reversed(rows)]
    lines += ["", "Alerts that fired up to this week (week, metric, change in percent):"]
    lines += [f"{w}, {m}, {c:+}" for w, m, c in fired] or ["none"]
    return "\n".join(lines)


def ticket(alert, week, other_alerts=(), table=None):
    text = "Alert: " + memo_rules.alert_sentence(alert, week)
    if other_alerts:
        text += "\nOther metrics that raised an alert in the same week: " + ", ".join(other_alerts) + "."
    text += "\nThe data go up to the end of that week."
    if table:
        text += "\n\nWeekly metrics:\n" + table
    return text


def server_process(db_path, log_path=None):
    """How to start the warehouse server as its own process."""
    arguments = ["-m", "investigator.server", "--db", db_path]
    if log_path:
        arguments += ["--log", log_path]
    environment = dict(os.environ, PYTHONPATH=ROOT + os.pathsep + os.environ.get("PYTHONPATH", ""))
    environment.pop("ANTHROPIC_API_KEY", None)     # the server never needs the key
    return StdioServerParameters(command=sys.executable, args=arguments, env=environment, cwd=ROOT)


def for_storage(content):
    """Content blocks without the long signature strings that only the API needs."""
    return [{k: v for k, v in block.items() if k not in ("signature", "data")} for block in content]


async def investigate(call_model, model_name, system, db_path, alert, week, other_alerts=(),
                      budget=None, log_path=None, server_target=None, max_queries=MAX_QUERIES):
    """Run one investigation and return its record: the memo, the steps, the counts and the cost."""
    started = time.time()
    record = {"system": system, "model": model_name, "week": week, "alert": alert, "memo": None, "status": "no_memo",
              "queries": 0, "turns": 0, "usd": 0.0, "tokens": {}, "steps": []}
    with_tools = system != "no_tools"
    prompt = system_prompt(system, max_queries)
    table = None if with_tools else weekly_table(db_path, week)
    messages = [{"role": "user", "content": ticket(alert, week, other_alerts, table)}]
    record["steps"].append({"type": "ticket", "text": messages[0]["content"]})

    async def loop(client):
        tools = [memo_rules.tool_schema(with_evidence=with_tools)]
        if client:
            listed = await client.list_tools()
            tools = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in listed.tools] + tools
        nudged = False
        for _ in range(MAX_TURNS):
            if budget:
                budget.check()
            answer = await asyncio.to_thread(call_model, model_name, prompt, messages, tools)
            usage = answer.get("usage") or {}
            cost = model_api.dollars(model_name, usage)
            record["usd"] += cost
            record["turns"] += 1
            for name, count in usage.items():
                if isinstance(count, int):
                    record["tokens"][name] = record["tokens"].get(name, 0) + count
            if budget:
                budget.add(cost)
            content = answer.get("content") or []
            messages.append({"role": "assistant", "content": content})
            record["steps"].append({"type": "model", "content": for_storage(content), "stop": answer.get("stop_reason")})
            calls = [block for block in content if block.get("type") == "tool_use"]
            if not calls:
                if nudged:
                    return
                nudged = True
                messages.append({"role": "user", "content": "Call submit_memo now with your conclusion."})
                continue
            results = []
            for call in calls:
                text, failed = await answer_call(call, client)
                results.append({"type": "tool_result", "tool_use_id": call["id"], "content": text, "is_error": failed})
                record["steps"].append({"type": "tool", "name": call["name"], "input": call.get("input"),
                                        "output": text[:4000], "is_error": failed})
            if record["memo"] is not None:
                record["status"] = "memo"
                return
            messages.append({"role": "user", "content": results})

    async def answer_call(call, client):
        name, arguments = call["name"], call.get("input") or {}
        if name == "submit_memo":
            found = memo_rules.problems(arguments, with_evidence=with_tools)
            if found:
                return "The memo was not accepted. " + " ".join(found), True
            record["memo"] = arguments
            return "Memo received.", False
        if client is None:
            return f"There is no tool named {name}.", True
        if name == "run_query":
            if record["queries"] >= max_queries:
                return f"You have used all {max_queries} queries. Call submit_memo now.", True
            record["queries"] += 1
        try:
            result = await client.call_tool(name, arguments)
        except Exception as error:      # the server refused the call itself, for example a missing argument
            return f"The call failed: {str(error)[:300]}", True
        text = "\n".join(block.text for block in result.content if getattr(block, "text", None))
        if name == "run_query":
            text += f"\n(queries used: {record['queries']} of {max_queries})"
        return text, bool(result.is_error)

    async def guarded(client):
        # Errors are kept inside the loop, so that the connection to the server closes in an orderly way.
        try:
            await loop(client)
        except model_api.BudgetReached:
            record["status"] = "budget"
        except model_api.Fatal as error:
            record["status"], record["error"] = "error", str(error)

    if with_tools:
        async with Client(server_target or server_process(db_path, log_path)) as client:
            await guarded(client)
    else:
        await guarded(None)
    record["seconds"] = round(time.time() - started, 1)
    record["usd"] = round(record["usd"], 6)
    return record


def run(*args, **kwargs):
    """investigate() for callers that are not async."""
    return asyncio.run(investigate(*args, **kwargs))

"""The warehouse server, called the way an agent calls it: through an MCP client."""
import asyncio
import json
import sys

from mcp import Client, StdioServerParameters

from investigator import server


def call(target, name, arguments):
    async def go():
        async with Client(target) as client:
            result = await client.call_tool(name, arguments)
            return result.is_error, result.content[0].text
    return asyncio.run(go())


def test_tools_and_answers(bot_case, tmp_path):
    db, _ = bot_case
    log = str(tmp_path / "queries.jsonl")
    target = server.make_server(db, log)

    async def names():
        async with Client(target) as client:
            return [t.name for t in (await client.list_tools()).tools]
    assert sorted(asyncio.run(names())) == ["describe_table", "list_tables", "run_query"]

    failed, text = call(target, "list_tables", {})
    tables = {t["table"]: t for t in json.loads(text)["tables"]}
    assert not failed and set(tables) == {"alerts", "events", "sessions", "weekly_metrics"}
    assert tables["events"]["rows"] > 100000 and "session" in tables["events"]["note"]
    assert "started_at" in tables["sessions"]["columns"]

    failed, text = call(target, "describe_table", {"table": "alerts"})
    assert not failed and [c["name"] for c in json.loads(text)["columns"]][:3] == ["week", "metric", "value"]

    failed, text = call(target, "run_query", {"sql": "SELECT COUNT(*) AS n FROM events", "max_rows": 5})
    answer = json.loads(text)
    assert not failed and answer["columns"] == ["n"] and answer["rows"][0][0] > 100000

    failed, text = call(target, "run_query", {"sql": "SELECT * FROM events", "max_rows": 7})
    answer = json.loads(text)
    assert answer["row_count"] == 7 and answer["more_rows_exist"] is True

    lines = [json.loads(line) for line in open(log)]
    assert len(lines) == 2 and all(line["ok"] for line in lines)


def test_refusals_reach_the_client_as_errors(bot_case, tmp_path):
    db, _ = bot_case
    log = str(tmp_path / "queries.jsonl")
    target = server.make_server(db, log)
    for sql, word in [
        ("DELETE FROM events", "SELECT"),
        ("SELECT 1; DROP TABLE events", "one statement"),
        ("SELECT * FROM read_csv('/etc/passwd')", "read_csv"),
        ("SELECT * FROM no_such_table", "no_such_table"),
    ]:
        failed, text = call(target, "run_query", {"sql": sql})
        assert failed and word in text, (sql, text)
    failed, text = call(target, "describe_table", {"table": "events; DROP TABLE events"})
    assert failed and "no table" in text
    assert sum(1 for line in open(log) if '"ok": false' in line) == 4


def test_the_connection_itself_cannot_write_or_read_files(bot_case):
    """Second layer: even without the guard, the connection refuses."""
    db, _ = bot_case
    warehouse = server.Warehouse(db)
    for sql in ["CREATE TABLE t AS SELECT 1", "COPY events TO '/tmp/out.csv'",
                "SELECT * FROM '/etc/passwd'", "SET enable_external_access = true"]:
        try:
            warehouse.con.execute(sql)
        except Exception:
            continue
        raise AssertionError(f"the connection accepted: {sql}")


def test_slow_query_is_stopped(bot_case):
    db, _ = bot_case
    target = server.make_server(db, max_seconds=0.3)
    failed, text = call(target, "run_query", {"sql": "SELECT COUNT(*) FROM events a, events b WHERE a.item_id <> b.item_id"})
    assert failed and "stopped" in text


def test_over_stdio(bot_case):
    """The same server as a separate process, which is how the agent starts it."""
    db, _ = bot_case
    target = StdioServerParameters(command=sys.executable, args=["-m", "investigator.server", "--db", db])
    failed, text = call(target, "run_query", {"sql": "SELECT COUNT(*) FROM alerts WHERE fired"})
    assert not failed and json.loads(text)["rows"][0][0] >= 1


def test_large_result_is_cut_to_its_first_rows(bot_case):
    db, _ = bot_case
    warehouse = server.Warehouse(db)
    answer = warehouse.run_query("SELECT repeat('x', 150) AS a, repeat('y', 150) AS b, ts FROM events", max_rows=200)
    assert 5 <= answer["row_count"] < 30 and answer["more_rows_exist"] is True
    assert len(json.dumps(answer)) < server.MAX_CHARS + 600
    small = warehouse.run_query("SELECT week, orders FROM weekly_metrics ORDER BY week", max_rows=200)
    assert small["row_count"] == 9 and small["more_rows_exist"] is False
